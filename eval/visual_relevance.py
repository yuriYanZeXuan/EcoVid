"""Visual Relevance (Vis-Rel, 1-5), following TheoremExplainAgent.

usage: python eval/visual_relevance.py <case_dir> [--bench eval/bench/bench60.json]

The judge sees a 3x3 storyboard of keyframes taken 72% into up to nine evenly spread narration sentences, the
sentence timeline, the topic brief and the probe summary of the video (rest-frame defect rate, above-chance onset
reveal rate, entity alignment error), and scores four dimensions on 1-5 plus per-tile grounding. Vis-Rel is the
`vis_rel` score: whether the frames accurately illustrate the concept and are cleanly laid out. Needs eval/def.json
and eval/probe15.json. Writes <case>/eval/visrel.json.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, case_paths, duration, frames_at, load_json, save_json  # noqa: E402
from judge_client import MODEL, ask, parse_json_as, text_part  # noqa: E402
from metrics import appear_alignment, entity_tae  # noqa: E402

PROMPT = """You are an expert evaluator of educational explainer videos.
Topic: "{title}" ({brief})

The attached storyboard image shows key frames sampled at 72% into each spoken narration sentence S1..S{n_tiles}.
Spoken narration timeline:
{sent_lines}

Automated render-tree geometry & timing probe summary for this video:
- Rest-frame spatial defect rate (text overlap / occlusion / off-canvas): {def_pct:.1f}%
- Above-chance sentence-onset element reveal rate (within ±0.5s): {align_orig_pct:+.1f}%
- Mean entity/keyword temporal alignment error (TAE): {tae_e:.2f}s

Evaluate this video strictly on FOUR literature-standard dimensions (1 to 5 scale, decimals like 4.2 allowed) plus per-sentence visual grounding:

1. **anim_sync (DataMagic IEEE VIS'26 F4: Animation Effectiveness & Temporal Sync, 1–5)**:
   - 5: Almost perfectly synchronized (<0.2s error); every spoken sentence triggers a clear, well-timed visual reveal, highlight, or step progression.
   - 4: Well synchronized (<0.5s); visuals track the narration closely with at most minor timing blemishes.
   - 3: Acceptable (<1.0s), but noticeable static stretches, delayed updates, or coarse scene-level timing.
   - 2: Frequent misalignments (>1.0s), frozen frames while narration continues, or anticipatory visual jumps.
   - 1: Severe desynchronization or broken rendering.

2. **vis_rel (TheoremExplainAgent ACL'25 Visual Relevance & Element Layout, 1–5)**:
   - Evaluates whether the visual frames accurately illustrate the theorem/concept's mathematical or scientific derivations AND whether elements are cleanly laid out without unintentional overlap, occlusion, or clipping (penalize proportional to the {def_pct:.1f}% rest-frame defect rate).

3. **mech_signal (Reels-RSI R2/R3 & AutoLectures Visual Signaling Principle, 1–5)**:
   - Evaluates whether the cause-and-effect mechanism or step-by-step derivation is visibly happening in diagrams/equations (not just decorative titles or plain text slides) AND whether the currently spoken step is visually singled out to guide the viewer's eye.

4. **vis_insight (DataMagic IEEE VIS'26 F2: Visually Verifiable Insight & Depth, 1–5)**:
   - Evaluates whether the core definitions, formulas, and concrete numerical examples stated in the narration are **visually verifiable and legible on screen**. If an insight/example is only stated verbally in narration and cannot be verified or read clearly on screen, score <= 2.5.

5. **sent_grounded (list of 0, 1, or 2 for each tile S1..S{n_tiles})**:
   - For each tile S_k:
     * 2 = tile S_k introduces or highlights a specific, legible visual step/formula/diagram for sentence S_k with zero text overlap/clipping;
     * 1 = tile S_k shows a generic topic diagram, repeats the previous tile without distinct visual progression, or has minor layout clutter;
     * 0 = mismatched, blank, frozen, or severely occluded.

Output ONLY valid JSON:
{{
  "anim_sync": 4.5,
  "vis_rel": 4.5,
  "mech_signal": 4.5,
  "vis_insight": 4.5,
  "sent_grounded": [2, 2, ...]
}}"""

TILE_W, TILE_H = 560, 315


def topic_meta(case: dict) -> tuple[str, str]:
    """(English title, brief in the run language) from the benchmark files, else the case topic."""
    for name in ("bench60.json", "mmmc40.json"):
        bench = load_json(os.path.join(ROOT, "eval", "bench", name), {}) or {}
        for t in bench.get("topics", []):
            if t.get("id") == case.get("id"):
                return t.get("title_en") or t.get("title", ""), t.get("brief") or t.get("title", "")
    return case.get("topic", ""), case.get("topic", "")


def chosen_sentences(sents: list[dict], dur: float) -> list[dict]:
    n = len(sents)
    if n == 0:
        return [{"idx": i + 1, "start": i * dur / 9, "end": (i + 1) * dur / 9, "text": ""} for i in range(9)]
    if n <= 9:
        return [{"idx": i + 1, **s} for i, s in enumerate(sents)]
    return [{"idx": k + 1, **sents[k]} for k in (round(i * (n - 1) / 8) for i in range(9))]


def storyboard(video: str, chosen: list[dict], dur: float) -> str:
    from PIL import Image

    times = [min(dur - 0.05, max(0.0, s["start"] + 0.72 * max(0.4, s["end"] - s["start"]))) for s in chosen]
    tiles = [f.resize((TILE_W, TILE_H), Image.Resampling.BILINEAR) for f in frames_at(video, times, width=1280)]
    rows = (len(tiles) + 2) // 3
    sheet = Image.new("RGB", (TILE_W * 3, TILE_H * rows), (16, 19, 24))
    for k, tile in enumerate(tiles):
        sheet.paste(tile, ((k % 3) * TILE_W, (k // 3) * TILE_H))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case_dir")
    a = ap.parse_args(argv)
    paths = case_paths(a.case_dir)
    case = load_json(paths["case"]) or {}
    sents = (load_json(paths["narration"]) or {}).get("sentences", [])
    frames = (load_json(paths["probe"], {}) or {}).get("frames", [])
    def_rate = (load_json(os.path.join(paths["eval"], "def.json"), {}) or {}).get("def") or 0.0
    align = appear_alignment(frames, sents)
    tae = entity_tae(frames, sents)
    title, brief = topic_meta(case)
    dur = duration(paths["video"])
    chosen = chosen_sentences(sents, dur)
    sheet = storyboard(paths["video"], chosen, dur)
    sent_lines = "\n".join(f"S{s['idx']} [{float(s['start']):.1f}s-{float(s['end']):.1f}s]: {s.get('text', '')[:140]}" for s in chosen)
    prompt = PROMPT.format(title=title, brief=brief[:200], n_tiles=len(chosen), sent_lines=sent_lines, def_pct=def_rate * 100.0,
                           align_orig_pct=(align if align is not None else 0.25) * 100.0, tae_e=tae if tae is not None else 0.50)
    res, raw = {}, ""
    for _ in range(2):
        try:
            raw, _ = ask([{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{sheet}"}}, text_part(prompt)], 600)
            res = parse_json_as(raw, want=dict)
            if "anim_sync" in res:
                break
        except (ValueError, RuntimeError):
            continue
    score = lambda k: float(res[k]) if isinstance(res.get(k), (int, float)) else None  # noqa: E731
    grounded = [min(2.0, max(0.0, float(x))) / 2.0 for x in res.get("sent_grounded", []) if isinstance(x, (int, float))]
    out = {"judge": MODEL, "visrel": score("vis_rel"), "anim_sync": score("anim_sync"), "mech_signal": score("mech_signal"),
           "vis_insight": score("vis_insight"), "sent_grounded": statistics.mean(grounded) if grounded else None,
           "probe_summary": {"def": def_rate, "align_orig": align, "tae_entity_s": tae}, "raw": raw[:1500]}
    save_json(os.path.join(paths["eval"], "visrel.json"), out)
    print(json.dumps({k: v for k, v in out.items() if k != "raw"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
