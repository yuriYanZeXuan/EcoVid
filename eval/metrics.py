"""Probe-derived responsiveness terms, M-KC and AES.

usage: python eval/metrics.py <case_dir>

Visual events come from the 15 Hz probe: an element appears or vanishes, moves or resizes by more than 1.5% of the
canvas height, changes opacity by more than 0.12, or changes its text. A frame's geometric delta sums, over non-text
elements, min(1, displacement / (0.1 H) + opacity change), and 1 for every non-text element that appears.
  S_sync  share of sentences with a visual event within 0.5 s of the sentence onset
  S_act   share of sentences with a visual event in [t_start - 0.35 s, t_end]
  P_geo   min(1, frames with geometric delta > 0.2 / max(6, 1.2 * max(6, sentences)))
  M-KC = (KC * (1 - Def.) * S_sync)^(1/3)
  AES  = 100 * (0.55 P_geo + 0.45 S_act) * (1 - 0.4 Def.)
Needs eval/probe15.json, eval/def.json and eval/kc.json; writes eval/metrics.json.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import case_paths, load_json, save_json  # noqa: E402

ONSET_TOL = 0.5
ACTIVE_LEAD = 0.35
WINDOW = 4.0


def visual_events(frames: list[dict]) -> tuple[list[float], list[tuple[float, float]]]:
    """(times of visual events, [(t, geometric delta)] per sampled frame)."""
    if not frames:
        return [], []
    width, height = float(frames[0].get("W", 1280) or 1280), float(frames[0].get("H", 720) or 720)
    tol = 0.015 * height
    events, activity = [], []
    prev: dict[str, dict] = {}
    prev_vis: set[str] = set()
    for idx, fr in enumerate(frames):
        cur = {it["key"]: it for it in fr.get("items", [])
               if (it.get("o") or 0) >= 0.1 and it.get("w", 0) > 0 and it.get("h", 0) > 0 and it["w"] * it["h"] < 0.88 * width * height}
        vis = {k for k, it in cur.items() if (it.get("o") or 0) >= 0.5}
        if idx > 0:
            n_ev = len(cur.keys() ^ prev.keys())
            geo = 0.0
            for k in cur.keys() & prev.keys():
                a, b = prev[k], cur[k]
                pos = max(abs(a["x"] - b["x"]), abs(a["y"] - b["y"]), abs(a["w"] - b["w"]), abs(a["h"] - b["h"]))
                op = abs((a.get("o") or 0) - (b.get("o") or 0))
                if pos > tol or op > 0.12 or a.get("s") != b.get("s"):
                    n_ev += 1
                    if b.get("k") != "text":
                        geo += min(1.0, pos / (0.1 * height) + op)
            geo += sum(1.0 for k in cur.keys() - prev.keys() if cur[k].get("k") != "text")
            if n_ev > 0 or (vis - prev_vis):
                events.append(fr["t"])
            activity.append((fr["t"], geo))
        prev, prev_vis = cur, vis
    return events, activity


def responsiveness(frames: list[dict], sentences: list[dict]) -> dict:
    events, activity = visual_events(frames)
    end_t = frames[-1]["t"] if frames else 0.0

    def nearest(t: float) -> float | None:
        d = [abs(e - t) for e in events if abs(e - t) <= WINDOW]
        return min(d) if d else None

    n = len(sentences)
    if not n:
        return {"s_sync": None, "s_act": None, "p_geo": None}
    onset = [nearest(s["start"]) for s in sentences]
    s_sync = sum(o is not None and o <= ONSET_TOL for o in onset) / n
    active = sum(1 for s in sentences
                 if s["start"] < end_t - 0.5 and any(s["start"] - ACTIVE_LEAD <= e <= min(s["end"], end_t) for e in events))
    geo_steps = sum(1 for _, g in activity if g > 0.2)
    p_geo = min(1.0, geo_steps / max(6.0, 1.2 * max(6, n)))
    return {"s_sync": s_sync, "s_act": active / n, "p_geo": p_geo, "events": len(events), "geo_steps": geo_steps}


STOP = {"the", "and", "for", "are", "but", "not", "you", "all", "any", "can", "had", "her", "was", "one", "our", "out", "has",
        "his", "how", "its", "may", "new", "now", "see", "two", "way", "who", "did", "get", "let", "say", "she", "too", "use",
        "this", "that", "with", "from", "they", "will", "what", "when", "then", "than", "them", "into", "each", "here",
        "there", "which", "their", "these", "those", "your", "just", "also", "only", "over", "some", "more", "most"}


def content_tokens(text: str) -> set[str]:
    text = re.sub(r"\[\[[^\]]*\]\]", " ", str(text).lower())
    cjk = {c for c in text if "\u3400" <= c <= "\u9fff"}
    words = {w for w in re.findall(r"[a-z]+", text) if len(w) >= 3 and w not in STOP}
    return cjk | words | set(re.findall(r"\d+(?:\.\d+)?", text))


def appear_alignment(frames: list[dict], sentences: list[dict], seed: int = 0) -> float | None:
    """Above-chance sentence-onset reveal rate: share of onsets with an element reveal (opacity crossing 0.5)
    within 0.5 s, minus the same share at random times."""
    if not frames or not sentences:
        return None
    prev: dict[str, float] = {}
    reveals = []
    for idx, fr in enumerate(frames):
        cur = {it["key"]: it.get("o") or 0 for it in fr.get("items", [])}
        if idx > 0 and any(o >= 0.5 and prev.get(k, 0) < 0.5 for k, o in cur.items()):
            reveals.append(fr["t"])
        prev = cur
    length = max([s["end"] for s in sentences] + reveals[-1:])
    rnd = random.Random(seed)

    def hit(t: float) -> bool:
        d = [abs(e - t) for e in reveals if abs(e - t) <= WINDOW]
        return bool(d) and min(d) <= ONSET_TOL

    onsets = sum(hit(s["start"]) for s in sentences) / len(sentences)
    chance = sum(hit(rnd.uniform(0, length)) for _ in range(20 * len(sentences))) / (20 * len(sentences))
    return onsets - chance


def entity_tae(frames: list[dict], sentences: list[dict]) -> float | None:
    """Mean seconds between a sentence onset and the on-screen reveal or update of a term it speaks (capped at 3 s)."""
    if not frames or not sentences:
        return None
    events, _ = visual_events(frames)
    height = float(frames[0].get("H", 720) or 720)
    active: dict[str, list[float]] = {}
    prev: dict[str, dict] = {}
    for fr in frames:
        cur = {it["key"]: it for it in fr.get("items", []) if (it.get("o") or 0) >= 0.1}
        for k, it in cur.items():
            if it.get("k") != "text" or not it.get("s"):
                continue
            p = prev.get(k)
            if p is None or (p.get("o") or 0) < 0.4 <= (it.get("o") or 0) or p.get("s") != it.get("s") \
                    or max(abs(p["x"] - it["x"]), abs(p["y"] - it["y"]), abs(p["w"] - it["w"])) > 0.015 * height:
                for tk in content_tokens(it["s"]):
                    active.setdefault(tk, []).append(fr["t"])
        prev = cur
    errs = []
    for s in sentences:
        s0, s1 = s["start"], s["end"]
        matched = [abs(t - s0) for tk in content_tokens(s["text"]) for t in active.get(tk, []) if s0 - 1.5 <= t <= s1 + 1.5]
        if matched:
            errs.append(min(3.0, min(matched)))
        else:
            near = [abs(e - s0) for e in events if s0 - 0.5 <= e <= s1 + 0.5]
            errs.append(min(3.0, min(near)) if near else 3.0)
    return sum(errs) / len(errs)


def combine(kc: float | None, defect: float, terms: dict) -> dict:
    out = {"aes": 100 * (0.55 * terms["p_geo"] + 0.45 * terms["s_act"]) * (1 - 0.4 * defect)}
    if kc is not None:
        out["mkc"] = (max(0.01, kc) * max(0.01, 1 - defect) * max(0.01, terms["s_sync"])) ** (1 / 3)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case_dir")
    a = ap.parse_args(argv)
    paths = case_paths(a.case_dir)
    probe = load_json(paths["probe"])
    narration = load_json(paths["narration"])
    if not probe or not narration:
        raise SystemExit("run eval/defect_rate.py first (needs eval/probe15.json and public/narration.json)")
    terms = responsiveness(probe["frames"], narration["sentences"])
    defect = (load_json(os.path.join(paths["eval"], "def.json"), {}) or {}).get("def") or 0.0
    kc = (load_json(os.path.join(paths["eval"], "kc.json"), {}) or {}).get("kc")
    out = {**terms, "def": defect, "kc": kc, **combine(kc, defect, terms)}
    save_json(os.path.join(paths["eval"], "metrics.json"), out)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
