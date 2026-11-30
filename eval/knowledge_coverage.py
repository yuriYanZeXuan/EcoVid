"""Knowledge Coverage (KC): two-stage evidence-verified quiz on the whole video.

usage: python eval/knowledge_coverage.py --build-bank --bench eval/bench/bench60.json --out eval/bench/kc_bank_bench60.json [--ids b01,b02]
       python eval/knowledge_coverage.py <case_dir> --bank eval/bench/kc_bank_bench60.json [--control <other_case_dir>]

Bank: per topic, 10 key knowledge points (4 remember, 4 understand, 2 apply), each with one four-option question,
written by the configured OpenAI-compatible model from the English topic title alone, never from any system's video; the correct
letter is re-shuffled with a fixed seed. One English bank is shared by every system.
Step 1  the judge watches the whole silent video and answers every question using only the video, describing the
        evidence, or answers NOT_COVERED. It also gives an approximate time, which is not scored.
Step 2  the judge watches the video again with all claimed answers, their evidence and the narration text, and decides
        for each claim whether the video really shows or says that evidence and whether it supports the answer.
Verdict taught_correct  supported and equal to the gold answer
        taught_wrong    supported but different from the gold answer
        not_taught      NOT_COVERED, or the evidence is not in the video
KC = taught_correct / N;  KE = taught_wrong / (taught_correct + taught_wrong).
--control repeats step 2 on another case's video; the share of claims still accepted is the false-acceptance rate.
Writes <case>/eval/kc.json.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import case_paths, judge_video, load_json, save_json  # noqa: E402
from judge_client import MODEL, ask, parse_json_as, text_part, video_part  # noqa: E402

BANK_MODEL = os.environ.get("OPENAI_MODEL") or MODEL

BANK_PROMPT = """You are preparing an assessment for an educational explainer video on the topic:

"{topic}"

The intended viewer is an undergraduate who has not studied this topic before. A good 2-4 minute explainer video on this topic should teach a set of key knowledge points.

List exactly {n} key knowledge points, ordered as a good explanation would introduce them. For each knowledge point, write one multiple-choice question with four options and exactly one correct answer that tests it.

Requirements:
- Levels: {n_remember} "remember" (definitions, facts, formulas), {n_understand} "understand" (why / what it means / how quantities relate), {n_apply} "apply" (use the idea on a small new case).
- Each question must be answerable by a viewer who watched a good explainer on this topic; it must not depend on any particular video's example values, colors, or wording.
- Everything must be factually correct. Distractors must be plausible but clearly wrong to someone who understood the point.
- Keep each question under 40 words and each option under 20 words.

Output only JSON, no markdown fences:
[{{"statement": "...", "level": "remember|understand|apply", "question": "...", "options": ["...", "...", "...", "..."], "answer_index": 0}}, ...]
"""

ANSWER_PROMPT = """You are checking which knowledge an educational video actually teaches.

Watch the whole video. Answer each multiple-choice question below using ONLY what is shown or said in this video.
Do not use your own knowledge. If the video does not show or say what is needed to answer a question, answer "NOT_COVERED".
For every question you answer, give the approximate time in seconds where the video teaches it, and describe the
evidence: what is on screen and, if there is narration, what is said.

Questions:
{questions}

Output only JSON, one entry per question:
[{{"id": "k1", "answer": "A|B|C|D|NOT_COVERED", "time_s": 12.5, "evidence": "..."}}]
"""

VERIFY_PROMPT = """You are checking claims about an educational video.{narration}

Each claim below says that this video teaches the answer to a question, with evidence. For each claim decide
whether the video really shows or says that evidence AND whether the evidence supports the claimed answer.
Judge only from this video, not from your own knowledge.

Claims:
{claims}

Output only JSON, one entry per claim:
[{{"id": "k1", "supported": true or false}}]
"""


def bank_topic(t: dict) -> str:
    return t.get("title_en") or t["title"]


def valid(item) -> bool:
    opts = item.get("options", []) if isinstance(item, dict) else []
    return (isinstance(opts, list) and len(opts) == 4 and len(set(map(str, opts))) == 4 and isinstance(item.get("answer_index"), int)
            and 0 <= item["answer_index"] < 4 and item.get("level") in ("remember", "understand", "apply")
            and bool(item.get("question")) and bool(item.get("statement")))


def generate(topic: str, n: int = 10, tries: int = 3) -> list[dict]:
    prompt = BANK_PROMPT.format(topic=topic, n=n, n_remember=4, n_understand=4, n_apply=2)
    for attempt in range(tries):
        try:
            raw, _ = ask([text_part(prompt)], 6000, temperature=None, model=BANK_MODEL)
            items = [x for x in parse_json_as(raw) if valid(x)]
            if len(items) >= n - 1:
                return items[:n]
            print(f"[retry {attempt + 1}] {topic}: only {len(items)} valid items", flush=True)
        except (RuntimeError, ValueError) as e:
            print(f"[retry {attempt + 1}] {topic}: {str(e)[:120]}", flush=True)
    raise RuntimeError(f"bank generation failed for {topic}")


def shuffle_options(items: list[dict], seed: int) -> list[dict]:
    rng = random.Random(seed)
    letters = "ABCD"
    out = []
    for i, it in enumerate(items):
        target = (i + rng.randrange(4)) % 4  # spread correct positions
        opts = [o for k, o in enumerate(it["options"]) if k != it["answer_index"]]
        rng.shuffle(opts)
        opts.insert(target, it["options"][it["answer_index"]])
        out.append({"id": f"k{i + 1}", "statement": it["statement"], "level": it["level"], "question": it["question"],
                    "options": dict(zip(letters, opts)), "answer": letters[target]})
    return out


def build_bank(bench_path: str, out_path: str, ids: set[str] | None, workers: int, seed: int = 0) -> None:
    topics = [t for t in load_json(bench_path)["topics"] if not ids or t["id"] in ids]
    bank = load_json(out_path, {}) or {}
    todo = [t for t in topics if t["id"] not in bank]

    def work(t):
        topic = bank_topic(t)
        return t, shuffle_options(generate(topic), zlib.crc32(f"{seed}|{topic}".encode()))

    with ThreadPoolExecutor(workers) as pool:
        for fut in as_completed([pool.submit(work, t) for t in todo]):
            try:
                t, items = fut.result()
            except RuntimeError as e:
                print(f"FAILED {e}", flush=True)
                continue
            bank[t["id"]] = {"topic": bank_topic(t), "items": items}
            save_json(out_path, dict(sorted(bank.items())))
            print(f"{len(bank)}/{len(topics)} {t['id']} {bank_topic(t)[:50]}", flush=True)


def fmt_options(it: dict) -> str:
    return "  ".join(f"{k}) {v}" for k, v in it["options"].items())


def fmt_questions(items: list[dict]) -> str:
    return "\n".join(f"[{it['id']}] {it['question']}  {fmt_options(it)}" for it in items)


def narration_text(transcript: list[dict] | None) -> str:
    if not transcript:
        return ""
    return '\nThe narration of the video is: "' + " ".join(s["text"] for s in transcript) + '"'


def ask_answers(video: str, items: list[dict]):
    raw, tokens = "", None
    for _ in range(2):
        raw, tokens = ask([video_part(video), text_part(ANSWER_PROMPT.format(questions=fmt_questions(items)))], 4000)
        try:
            answers = {a["id"]: a for a in parse_json_as(raw) if isinstance(a, dict) and "id" in a}
        except ValueError:
            continue
        if answers:
            return answers, tokens, None
    return {}, tokens, raw[:2000]


def verify(video: str, items: list[dict], records: list[dict], transcript: list[dict] | None) -> dict:
    """{id: supported} for every record with an A-D answer, from one judge call on the whole video."""
    claims = [(it, r) for it, r in zip(items, records) if r["answer"] in ("A", "B", "C", "D")]
    if not claims:
        return {}
    text = "\n".join(f"[{it['id']}] Question: {it['question']}  Options: {fmt_options(it)}  Claimed answer: {r['answer']}  "
                     f"Evidence: {r['evidence'] or ''}" for it, r in claims)
    for _ in range(2):
        raw, _ = ask([video_part(video), text_part(VERIFY_PROMPT.format(narration=narration_text(transcript), claims=text))], 2000)
        try:
            got = {v["id"]: bool(v.get("supported")) for v in parse_json_as(raw) if isinstance(v, dict) and "id" in v}
        except ValueError:
            continue
        return {it["id"]: got.get(it["id"], False) for it, _ in claims}
    return {it["id"]: False for it, _ in claims}


def score(r: dict) -> dict:
    recs = r["records"]
    tc = sum(x["verdict"] == "taught_correct" for x in recs)
    tw = sum(x["verdict"] == "taught_wrong" for x in recs)
    n = max(1, len(recs))
    r.update(n=len(recs), kc=tc / n, ke=tw / (tc + tw) if tc + tw else 0.0, taught_correct=tc, taught_wrong=tw,
             answered_without_evidence=sum(x["answer"] == x["gold"] and x["verdict"] == "not_taught" for x in recs))
    for level in ("remember", "understand", "apply"):
        lv = [x for x in recs if x["level"] == level]
        r[f"kc_{level}"] = sum(x["verdict"] == "taught_correct" for x in lv) / len(lv) if lv else None
    return r


def evaluate(case_dir: str, bank_path: str, control_dir: str | None = None) -> dict:
    paths = case_paths(case_dir)
    case = load_json(paths["case"]) or {}
    bank = load_json(bank_path) or {}
    entry = bank.get(case.get("id"))
    if entry is None:
        raise SystemExit(f"no bank entry for {case.get('id')} in {bank_path} (build it with --build-bank --ids {case.get('id')})")
    items = [it for it in entry["items"] if not it.get("excluded")]
    transcript = [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in (load_json(paths["narration"]) or {}).get("sentences", [])]
    video = judge_video(case_dir)
    answers, tokens, raw = ask_answers(video, items)
    records = []
    for it in items:
        a = answers.get(it["id"], {})
        ans = str(a.get("answer", "NOT_COVERED")).strip().upper()[:11]
        records.append({"id": it["id"], "level": it["level"], "gold": it["answer"], "answer": ans, "time_s": a.get("time_s"),
                        "evidence": a.get("evidence"), "supported": None, "verdict": "not_taught"})
    supported = verify(video, items, records, transcript)
    control = verify(judge_video(control_dir), items, records, None) if control_dir else {}
    for r in records:
        if r["id"] in supported:
            r["supported"] = supported[r["id"]]
            if r["supported"]:
                r["verdict"] = "taught_correct" if r["answer"] == r["gold"] else "taught_wrong"
        if r["id"] in control:
            r["supported_control"] = control[r["id"]]
    return score({"topic": entry["topic"], "judge": MODEL, "stage1_ok": bool(answers), "stage1_raw": raw,
                  "stage1_prompt_tokens": tokens, "control_case": control_dir, "records": records})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case_dir", nargs="?")
    ap.add_argument("--bank", default="")
    ap.add_argument("--control", default="", help="another case whose video should not support these claims")
    ap.add_argument("--build-bank", action="store_true")
    ap.add_argument("--bench", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--ids", default="", help="comma-separated topic ids to build (default: all)")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args(argv)
    if a.build_bank:
        build_bank(a.bench, a.out, set(a.ids.split(",")) if a.ids else None, a.workers)
        return 0
    res = evaluate(a.case_dir, a.bank, a.control or None)
    save_json(os.path.join(case_paths(a.case_dir)["eval"], "kc.json"), res)
    print(json.dumps({k: res[k] for k in ("kc", "ke", "taught_correct", "taught_wrong", "n", "stage1_ok")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
