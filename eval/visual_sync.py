"""Visual Synchronization (VS): sentence-level grounding as a forced choice on silent clips.

usage: python eval/visual_sync.py <case_dir> [--control <other_case_dir>] [--workers 8]

For each narration sentence the judge sees the silent clip [start, end] (at least 1 s, at most MAX_CLIP s; clips under
MIN_JUDGE_CLIP s hold their last frame, since the judge API rejects shorter videos) and picks
which of several sentences it illustrates. The options are the true sentence and its nearest neighbours (s_m, s_m-1,
s_m+1, then s_m-2 or s_m+2) plus "None of these", so a picture that lags or leads the narration gets a neighbour picked.
On-screen copies of the spoken sentence (subtitles, narration repeated as text), found with the 15 Hz probe, are
blacked out first; otherwise the judge could read the answer instead of matching the picture.
  VS   = share of sentences matched to the right sentence
  lag  = share matched to the previous sentence; lead = share matched to the next one; none = "None of these"
--control uses the sentences of another case as options, so the right answer is always "None of these".
Needs eval/probe15.json (eval/defect_rate.py) for the masks. Writes <case>/eval/vs.json (or vs_control.json).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import string
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import case_paths, clip, duration, load_json, save_json  # noqa: E402
from judge_client import MODEL, ask, parse_json_as, text_part, video_part  # noqa: E402

MAX_CLIP = 8.0
MIN_JUDGE_CLIP = 2.1
N_OPTIONS = 4

PROMPT = """This is a {dur:.1f}-second clip from an educational video. Black boxes hide any on-screen copy of the narration.
Which narration sentence is this clip illustrating? Decide from the visual content (objects, diagrams, formulas,
labels, motion), not from general topic similarity.

{options}

Output only JSON: {{"choice": "<letter>", "reason": "..."}}
"""


def tokens(s: str) -> set[str]:
    s = re.sub(r"\[\[[^\]]*\]\]", " ", s.lower())
    if re.search(r"[\u3400-\u9fff]", s):
        return {c for c in s if "\u3400" <= c <= "\u9fff"}
    return set(re.findall(r"[a-z0-9]+", s))


def copy_masks(frames: list[dict], start: float, end: float, sentence: str, scale: float) -> list[list[int]]:
    """Boxes of on-screen text that repeats the spoken sentence while it is spoken."""
    want = tokens(sentence)
    boxes = set()
    for fr in frames:
        if not (start - 0.25 <= fr["t"] <= end + 0.25):
            continue
        for it in fr.get("items", []):
            if it.get("k") != "text" or not it.get("s"):
                continue
            have = tokens(it["s"])
            if len(have) >= 4 and len(have & want) / len(have) >= 0.7:
                boxes.add(tuple(int(round(it[k] * scale)) for k in ("x", "y", "w", "h")))
    return [list(b) for b in sorted(boxes)]


def options_for(n: int, i: int, k: int = N_OPTIONS) -> list[int]:
    near = sorted((j for j in range(n) if j != i), key=lambda j: abs(j - i))
    return [i] + near[: k - 1]


def judge_sentence(job: dict) -> dict | None:
    s, i, sents, video, total, tmp, control_texts = job["s"], job["i"], job["sents"], job["video"], job["total"], job["tmp"], job["control"]
    start = s["start"]
    end = min(max(s["end"], start + 1.0), start + MAX_CLIP, total)
    if end - start < 0.5:
        return None
    rng = random.Random(f"{os.path.basename(os.path.dirname(os.path.dirname(video)))}|{i}")
    if control_texts:
        texts = [(None, t) for t in rng.sample(control_texts, min(N_OPTIONS, len(control_texts)))]
    else:
        texts = [(j, sents[j]["text"]) for j in options_for(len(sents), i)]
    rng.shuffle(texts)
    letters = string.ascii_uppercase[: len(texts) + 1]
    menu = "\n".join(f"{l}. {t}" for l, (_, t) in zip(letters, texts)) + f"\n{letters[-1]}. None of these."
    c = clip(video, start, end, os.path.join(tmp, f"s{i:02d}_{start:.2f}_{end:.2f}.mp4"), job["masks"], min_len=MIN_JUDGE_CLIP)
    try:
        raw, _ = ask([video_part(c), text_part(PROMPT.format(dur=end - start, options=menu))], 600)
        choice = str(parse_json_as(raw, want=dict).get("choice", "")).strip().upper()[:1]
    except (ValueError, RuntimeError) as e:
        return {"id": s.get("id"), "start": start, "end": end, "error": str(e)[:200]}
    picked = texts[letters.index(choice)][0] if choice in letters[:-1] else None
    outcome = ("none" if choice == letters[-1] else "invalid" if choice not in letters
               else "control_matched" if control_texts else "correct" if picked == i
               else "lag" if picked == i - 1 else "lead" if picked == i + 1 else "other")
    return {"id": s.get("id"), "start": start, "end": end, "text": s["text"], "options": len(texts), "masks": len(job["masks"]),
            "outcome": outcome, "picked": None if picked is None else sents[picked]["text"], "raw": raw[:300]}


def evaluate(case_dir: str, control: str | None, workers: int) -> dict:
    paths = case_paths(case_dir)
    sents = (load_json(paths["narration"]) or {}).get("sentences", [])
    probe = load_json(paths["probe"], {}) or {}
    frames = probe.get("frames", [])
    video = paths["video"]
    total = duration(video)
    wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width", "-of", "csv=p=0", video],
                        capture_output=True, text=True, check=True).stdout.strip()
    scale = float(wh) / float(probe.get("width", 1280) or 1280)
    control_texts = [s["text"] for s in (load_json(case_paths(control)["narration"]) or {}).get("sentences", [])] if control else None
    tmp = os.path.join(paths["eval"], "vs_clips")
    jobs = [{"s": s, "i": i, "sents": sents, "video": video, "total": total, "tmp": tmp, "control": control_texts,
             "masks": copy_masks(frames, s["start"], s["end"], s["text"], scale)} for i, s in enumerate(sents)]
    with ThreadPoolExecutor(workers) as pool:
        judged = [r for r in pool.map(judge_sentence, jobs) if r is not None]
    rs = [r for r in judged if "error" not in r]
    n = len(rs)
    share = lambda o: sum(r["outcome"] == o for r in rs) / n if n else None  # noqa: E731
    return {"judge": MODEL, "control": control, "sentences": n, "errors": len(judged) - n,
            "vs": share("correct"), "lag": share("lag"), "lead": share("lead"), "other": share("other"),
            "none": share("none"), "control_matched": share("control_matched"),
            "chance": sum(1 / r["options"] for r in rs) / n if n else None, "detail": judged}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case_dir")
    ap.add_argument("--control", default="")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args(argv)
    res = evaluate(a.case_dir, a.control or None, a.workers)
    name = "vs_control.json" if a.control else "vs.json"
    save_json(os.path.join(case_paths(a.case_dir)["eval"], name), res)
    print(json.dumps({k: v for k, v in res.items() if k != "detail"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
