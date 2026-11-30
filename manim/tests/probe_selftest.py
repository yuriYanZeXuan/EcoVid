"""Manim carrier self-test without an LLM or TTS.

A fixture narration and a scene with planted defects (text overlap, a shape drawn
over a label, off-frame text, small text and a late sentence onset) must produce
exactly those residuals from the dry-run probe.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

MN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(MN)

SCENE = '''from manim import *
from runtime_manim import A, at, NarratedScene


class Direct(NarratedScene):
    def construct(self):
        title = Text("Planted title", font_size=40).move_to([-3.5, 3.2, 0])
        at(self, A["s1"])
        self.play(FadeIn(title), run_time=2.5)
        under = Text("Second line", font_size=40).move_to([-3.3, 3.0, 0])
        at(self, A["s2"])
        self.play(FadeIn(under), run_time=0.5)
        label = Text("hidden label", font_size=28).move_to([3, 0, 0])
        self.add(label)
        self.play(FadeIn(Square(side_length=3, fill_color=BLUE, fill_opacity=1).move_to([3, 0, 0])), run_time=0.5)
        at(self, A["s3"])
        self.play(FadeIn(Text("off the frame", font_size=30).move_to([6.9, -2, 0])), run_time=0.5)
        self.add(Text("tiny", font_size=12).move_to([-5, -3, 0]))
'''


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="manim-selftest-")
    try:
        shutil.copytree(os.path.join(MN, "template"), tmp, dirs_exist_ok=True)
        shutil.copy(os.path.join(MN, "runtime_manim.py"), tmp)
        os.makedirs(os.path.join(tmp, "public"))
        with open(os.path.join(tmp, "public", "narration.json"), "w") as f:
            json.dump({"duration": 6.0, "anchors": {"s1": 0.1, "s2": 2.0, "s3": 4.0},
                       "sentences": [{"id": "s1", "text": "One.", "start": 0.1, "end": 1.9},
                                     {"id": "s2", "text": "Two.", "start": 2.0, "end": 3.9},
                                     {"id": "s3", "text": "Three.", "start": 4.0, "end": 5.9}]}, f)
        with open(os.path.join(tmp, "scene.py"), "w") as f:
            f.write(SCENE)
        lint = subprocess.run([sys.executable, os.path.join(MN, "harness", "lint_manim.py"), tmp], capture_output=True, text=True)
        assert json.loads(lint.stdout)["ok"], lint.stdout
        probe = subprocess.run([sys.executable, os.path.join(MN, "harness", "probe_manim.py"), tmp, "--hz", "8"],
                               capture_output=True, text=True, cwd=tmp)
        assert json.loads(probe.stdout.strip().splitlines()[-1])["ok"], probe.stdout + probe.stderr
        env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "ecovid"))
        report = subprocess.run([sys.executable, "-m", "core.probe_report", os.path.join(tmp, "logs", "probe.json"), "--visual"],
                                capture_output=True, text=True, env=env).stdout
        for needle in ("TIMING @ s2", "OVERLAP", "OCCLUSION", "OVERFLOW", "SMALL TEXT"):
            assert needle in report, f"missing {needle}:\n{report}"
        print("manim probe self-test ok")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
