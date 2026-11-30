"""Turn a layout probe into a compact text residual, or build a contact sheet.

usage: python -m core.probe_report logs/probe.json [--visual] [--json logs/check.json]
       python -m core.probe_report --sheet out/video.mp4 --out out/contact_sheet.jpg
                                 [--narration public/narration.json] [--cols 3 --rows 3]

Contiguous violations of the same element pair are merged into one defect and
mapped to the sentence anchors they span. Exit code 1 when blocking defects remain.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

from .geometry import CLEARANCE, MARGIN, MIN_CONTRAST, Defect, frame_defects, motion, sentence_of, static_defect_rate

LABELS = {
    "timing": "TIMING",
    "overlap": "OVERLAP",
    "occlusion": "OCCLUSION",
    "overflow": "OVERFLOW",
    "contrast": "LOW CONTRAST",
    "small_text": "SMALL TEXT",
}


@dataclass
class Group:
    type: str
    keys: tuple[str, ...]
    names: tuple[str, ...]
    t0: float
    t1: float
    frames: int = 1
    worst: Defect | None = None
    moving: list[bool] = field(default_factory=list)

    @property
    def transient(self) -> bool:
        return self.frames <= 1 and all(self.moving)


def group_defects(frames: list[dict], visual: bool, min_font: float | None = None) -> list[Group]:
    if not frames:
        return []
    step = frames[1]["t"] - frames[0]["t"] if len(frames) > 1 else 0.125
    moves = motion(frames)
    active: dict[tuple, Group] = {}
    done: list[Group] = []
    for idx, fr in enumerate(frames):
        t = fr["t"]
        nxt = moves[idx + 1] if idx + 1 < len(moves) else set()
        for d in frame_defects(fr, visual=visual, min_font=min_font):
            k = (d.type, d.keys)
            g = active.get(k)
            moving = any(key in moves[idx] or key in nxt for key in d.keys)
            if g is not None and t - g.t1 <= 1.6 * step + 1e-6:
                g.t1 = t
                g.frames += 1
                g.moving.append(moving)
                if g.worst is None or _severity(d) > _severity(g.worst):
                    g.worst = d
            else:
                if g is not None:
                    done.append(g)
                active[k] = Group(d.type, d.keys, d.names, t, t, 1, d, [moving])
    done.extend(active.values())
    done.sort(key=lambda g: (g.t0, g.type))
    return done


def _severity(d: Defect) -> float:
    if d.type in ("contrast", "small_text"):
        return -d.ratio
    return d.ratio


def _fmt_box(b) -> str:
    x, y, w, h = b
    return f"x={x:.0f} y={y:.0f} w={w:.0f} h={h:.0f}"


def _span(g: Group, sentences: list[dict]) -> str:
    a = sentence_of(g.t0, sentences) if sentences else None
    b = sentence_of(g.t1, sentences) if sentences else None
    where = a if a == b else f"{a}–{b}"
    when = f"{g.t0:.1f}s" if g.t1 - g.t0 < 0.05 else f"{g.t0:.1f}–{g.t1:.1f}s"
    return f"{where} {when}" if where and where != "None" else when


def _overlap_fix(a, b, width: float, height: float) -> str:
    shifts = {
        "down": a[1] + a[3] - b[1] + CLEARANCE,
        "up": b[1] + b[3] - a[1] + CLEARANCE,
        "right": a[0] + a[2] - b[0] + CLEARANCE,
        "left": b[0] + b[2] - a[0] + CLEARANCE,
    }

    def fits(direction: str, d: float) -> bool:
        x, y, w, h = b
        x += d if direction == "right" else -d if direction == "left" else 0
        y += d if direction == "down" else -d if direction == "up" else 0
        return x >= MARGIN - 1 and y >= MARGIN - 1 and x + w <= width - MARGIN + 1 and y + h <= height - MARGIN + 1

    ranked = sorted(shifts.items(), key=lambda kv: kv[1])
    feasible = [(k, v) for k, v in ranked if v > 0 and fits(k, v)]
    pick = feasible[:2] or ranked[:2]
    moves = " or ".join(f"{k} ≥{v:.0f}px" for k, v in pick)
    return f"move the second {moves} (keeps {CLEARANCE}px clearance), shrink one, or fade the earlier one out first"


def _fix(g: Group, width: float, height: float) -> str:
    d = g.worst
    if d is None:
        return ""
    if d.type == "overlap":
        return _overlap_fix(d.boxes[0], d.boxes[1], width, height)
    if d.type == "occlusion":
        return "move the text off the shape, or put the shape behind the text (render it earlier / lower zIndex)"
    if d.type == "overflow" and "clipped" in d.detail:
        return f"{d.detail['clipped']}% of the text is cut off by its container; enlarge the box or shorten the text"
    if d.type == "overflow":
        sides = d.detail.get("sides", {})
        parts = [f"{v}px past the {k} edge" for k, v in sides.items()]
        return f"{', '.join(parts) or 'outside the canvas'}; keep it inside a {MARGIN}px margin or shrink it"
    if d.type == "contrast":
        return f"{d.detail.get('fg')} on {d.detail.get('bg')} is {d.ratio:.1f}:1; need ≥{MIN_CONTRAST}:1"
    if d.type == "small_text":
        return f"font size {d.ratio:.0f} < {d.detail.get('min', 24):.0f}; enlarge it"
    return ""


def idle_sentences(frames: list[dict], sentences: list[dict]) -> list[str]:
    """Sentences during which nothing on screen appears, moves or fades."""
    if not frames or not sentences:
        return []
    moves = motion(frames)
    idle = []
    for i, s in enumerate(sentences):
        stop = sentences[i + 1]["start"] if i + 1 < len(sentences) else frames[-1]["t"] + 1
        active = any(moves[k] for k, fr in enumerate(frames) if s["start"] - 0.2 <= fr["t"] < stop and k > 0)
        if not active:
            idle.append(s["id"])
    return idle


def residual(probe: dict, visual: bool = True, max_items: int = 12) -> tuple[str, dict]:
    frames = probe.get("frames") or []
    width, height = float(probe.get("width", 1280)), float(probe.get("height", 720))
    sentences = (probe.get("narration") or {}).get("sentences") or []
    groups = group_defects(frames, visual, probe.get("min_font"))
    blocking = [g for g in groups if not g.transient]
    transient = [g for g in groups if g.transient]
    extra = list(probe.get("extra_defects") or [])
    counts: dict[str, int] = {}
    for g in blocking:
        counts[g.type] = counts.get(g.type, 0) + 1
    if extra:
        counts["timing"] = len(extra)
    def_rate, bad, rest = static_defect_rate(frames)
    hz = probe.get("hz", 8)
    lines = []
    if blocking or extra:
        kinds = ", ".join(f"{v} {LABELS[k].lower()}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
        lines.append(f"GEOMETRY CHECK: {len(blocking) + len(extra)} defects ({kinds}) over {len(frames)} probed frames at {hz:g} Hz.")
        for n, msg in enumerate(extra, 1):
            lines.append(f"T{n}. {msg}")
        for n, g in enumerate(blocking[:max_items], 1):
            d = g.worst
            assert d is not None
            if len(d.names) == 2:
                what = f'{d.names[0]} [{_fmt_box(d.boxes[0])}] × {d.names[1]} [{_fmt_box(d.boxes[1])}]'
            else:
                what = f'{d.names[0]} [{_fmt_box(d.boxes[0])}]'
            ratio = f" {d.ratio * 100:.0f}%" if d.type in ("overlap", "occlusion", "overflow") else ""
            lines.append(f"{n}. {LABELS[g.type]}{ratio} @ {_span(g, sentences)}: {what} — {_fix(g, width, height)}")
        if len(blocking) > max_items:
            lines.append(f"... {len(blocking) - max_items} more of the same kinds; fix the listed ones first.")
    else:
        lines.append(f"GEOMETRY CHECK: clean — 0 defects over {len(frames)} probed frames at {hz:g} Hz.")
    if transient:
        spots = ", ".join(sorted({_span(g, sentences).split(' ')[0] for g in transient}))
        lines.append(f"Advisory (not blocking): {len(transient)} brief collisions during transitions at {spots}.")
    summary = {
        "defects": len(blocking) + len(extra),
        "counts": counts,
        "transient": len(transient),
        "idle_sentences": idle_sentences(frames, sentences),
        "static_defect_rate": round(def_rate, 4),
        "rest_frames": rest,
        "rest_frames_with_defects": bad,
        "frames": len(frames),
        "groups": [
            {
                "type": g.type,
                "names": list(g.names),
                "t0": g.t0,
                "t1": g.t1,
                "frames": g.frames,
                "transient": g.transient,
                "anchor": sentence_of(g.t0, sentences) if sentences else None,
                "ratio": round(g.worst.ratio, 4) if g.worst else None,
            }
            for g in groups
        ],
    }
    return "\n".join(lines), summary


def sheet_times(duration: float, narration: dict | None, count: int) -> list[float]:
    sentences = (narration or {}).get("sentences") or []
    if len(sentences) >= count:
        picks = [round(i * (len(sentences) - 1) / (count - 1)) for i in range(count)]
        return [min(duration - 0.05, (sentences[p]["start"] + sentences[p]["end"]) / 2) for p in picks]
    return [duration * (k + 0.5) / count for k in range(count)]


def video_duration(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True, timeout=60).stdout.strip()
    return float(out or 0)


def contact_sheet(video: str, out: str, narration: dict | None = None, cols: int = 3, rows: int = 3,
                  times: list[float] | None = None, tile_w: int = 426) -> str:
    from PIL import Image, ImageDraw

    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required for contact sheets")
    duration = video_duration(video)
    times = times or sheet_times(duration, narration, cols * rows)
    sentences = (narration or {}).get("sentences") or []
    tiles = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, t in enumerate(times):
            png = os.path.join(tmp, f"{k}.png")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", video,
                            "-frames:v", "1", "-vf", f"scale={tile_w}:-2", png], check=True, timeout=120)
            img = Image.open(png).convert("RGB")
            label = f"{t:.1f}s" + (f" {sentence_of(t, sentences)}" if sentences else "")
            draw = ImageDraw.Draw(img)
            draw.rectangle([0, 0, 8 + 7 * len(label), 16], fill=(0, 0, 0))
            draw.text((4, 2), label, fill=(255, 255, 0))
            tiles.append(img)
    th = tiles[0].height
    sheet = Image.new("RGB", (cols * tile_w + (cols - 1) * 4, rows * th + (rows - 1) * 4), (40, 40, 40))
    for k, img in enumerate(tiles[: cols * rows]):
        r, c = divmod(k, cols)
        sheet.paste(img, (c * (tile_w + 4), r * (th + 4)))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    sheet.save(out, quality=82)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("probe", nargs="?")
    ap.add_argument("--visual", action="store_true", help="also check contrast and minimum font size")
    ap.add_argument("--json", default="")
    ap.add_argument("--max-items", type=int, default=12)
    ap.add_argument("--sheet", default="", help="video to sample for a contact sheet")
    ap.add_argument("--out", default="out/contact_sheet.jpg")
    ap.add_argument("--narration", default="")
    ap.add_argument("--cols", type=int, default=3)
    ap.add_argument("--rows", type=int, default=3)
    ap.add_argument("--times", default="", help="comma-separated seconds")
    a = ap.parse_args(argv)

    if a.sheet:
        narration = json.load(open(a.narration, encoding="utf-8")) if a.narration and os.path.exists(a.narration) else None
        times = [float(x) for x in a.times.split(",") if x.strip()] or None
        print(contact_sheet(a.sheet, a.out, narration, a.cols, a.rows, times))
        return 0

    if not a.probe:
        ap.error("probe path required")
    probe = json.load(open(a.probe, encoding="utf-8"))
    if not probe.get("ok", False):
        print(f"PROBE FAILED at {probe.get('stage', '?')}:\n{probe.get('error', '')}")
        return 2
    text, summary = residual(probe, visual=a.visual, max_items=a.max_items)
    if probe.get("pageErrors"):
        text += "\nBrowser errors: " + " | ".join(e[:160] for e in probe["pageErrors"][:3])
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
    print(text)
    return 1 if summary["defects"] else 0


if __name__ == "__main__":
    sys.exit(main())
