"""Shared helpers for the evaluation scripts (case files, frame extraction)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ECOVID = os.path.join(ROOT, "ecovid")
if ECOVID not in sys.path:
    sys.path.insert(0, ECOVID)


def load_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def case_paths(case_dir: str) -> dict:
    case_dir = os.path.abspath(case_dir)
    return {
        "case": os.path.join(case_dir, "case.json"),
        "video": os.path.join(case_dir, "out", "video.mp4"),
        "narration": os.path.join(case_dir, "public", "narration.json"),
        "script": os.path.join(case_dir, "script.md"),
        "eval": os.path.join(case_dir, "eval"),
        "probe": os.path.join(case_dir, "eval", "probe15.json"),
    }


def frames_at(video: str, times: list[float], width: int = 640):
    """Extract frames (PIL images) at the given seconds; audio is never used."""
    from PIL import Image

    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, t in enumerate(times):
            p = os.path.join(tmp, f"{k}.png")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", video,
                            "-frames:v", "1", "-an", "-vf", f"scale={width}:-2", p], check=True, timeout=120)
            out.append(Image.open(p).convert("RGB"))
    return out


def strip(images, gap: int = 6):
    from PIL import Image

    w = sum(i.width for i in images) + gap * (len(images) - 1)
    h = max(i.height for i in images)
    canvas = Image.new("RGB", (w, h), (32, 32, 32))
    x = 0
    for i in images:
        canvas.paste(i, (x, 0))
        x += i.width + gap
    return canvas


def grid(images, cols: int, gap: int = 6, labels: list[str] | None = None):
    from PIL import Image, ImageDraw

    rows = (len(images) + cols - 1) // cols
    w, h = images[0].width, images[0].height
    canvas = Image.new("RGB", (cols * w + (cols - 1) * gap, rows * h + (rows - 1) * gap), (32, 32, 32))
    for k, img in enumerate(images):
        r, c = divmod(k, cols)
        canvas.paste(img, (c * (w + gap), r * (h + gap)))
        if labels:
            d = ImageDraw.Draw(canvas)
            d.rectangle([c * (w + gap), r * (h + gap), c * (w + gap) + 34, r * (h + gap) + 20], fill=(0, 0, 0))
            d.text((c * (w + gap) + 4, r * (h + gap) + 4), labels[k], fill=(255, 255, 0))
    return canvas


def duration(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def clip(video: str, start: float, end: float, out: str, masks=(), width: int | None = None, min_len: float = 0.0) -> str:
    """Re-encoded silent [start, end] excerpt (frame-accurate); `masks` are [x, y, w, h] boxes painted black.
    Excerpts shorter than min_len hold their last frame (the judge API rejects videos under about 2 s)."""
    if not os.path.exists(out):
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        filters = [f"drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill" for x, y, w, h in masks]
        if width:
            filters.append(f"scale={width}:-2")
        if end - start < min_len:
            filters.append(f"tpad=stop_mode=clone:stop_duration={min_len - (end - start):.2f}")
        vf = ["-vf", ",".join(filters)] if filters else []
        tmp = out + ".part.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{end - start:.2f}", "-i", video,
                        *vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", tmp], check=True, timeout=600)
        os.replace(tmp, out)
    return out


def judge_video(case_dir: str, width: int = 960) -> str:
    """Silent copy of the rendered video, scaled for the judge request (it samples frames itself)."""
    paths = case_paths(case_dir)
    out = os.path.join(paths["eval"], f"judge_{width}.mp4")
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(paths["video"]):
        if os.path.exists(out):
            os.remove(out)
        clip(paths["video"], 0.0, duration(paths["video"]), out, width=width)
    return out
