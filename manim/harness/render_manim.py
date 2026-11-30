"""Render a Manim case to out/video.mp4 (1280x720, 30 fps, narration attached).

usage: python render_manim.py <caseDir> [--quality m]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("case_dir")
    ap.add_argument("--quality", default="m", help="manim quality flag: l, m (720p30), h, p, k")
    a = ap.parse_args(argv)
    case_dir = os.path.abspath(a.case_dir)
    media = os.path.join(case_dir, ".cache", "media")
    started = time.time()
    env = {k: v for k, v in os.environ.items() if k != "ECOVID_MANIM_PROBE"}
    env["PYTHONPATH"] = case_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    cmd = [sys.executable, "-m", "manim", "render", f"-q{a.quality}", "--disable_caching", "--media_dir", media,
           "-o", "video", "--progress_bar", "none", "scene.py", "Direct"]
    r = subprocess.run(cmd, cwd=case_dir, env=env, capture_output=True, text=True, timeout=3600)
    found = sorted(glob.glob(os.path.join(media, "videos", "scene", "*", "video.mp4")), key=os.path.getmtime)
    if r.returncode != 0 or not found:
        tail = "\n".join((r.stderr or r.stdout).strip().splitlines()[-14:])
        print(json.dumps({"ok": False, "error": tail}))
        return 2
    out = os.path.join(case_dir, "out", "video.mp4")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    shutil.copyfile(found[-1], out)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out],
                           capture_output=True, text=True)
    seconds = float(probe.stdout.strip() or 0)
    print(json.dumps({"ok": True, "out": out, "seconds": seconds, "durationInFrames": round(seconds * 30),
                      "elapsed": round(time.time() - started, 1)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
