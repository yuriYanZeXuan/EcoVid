"""Symbolic TTS timing runtime for Manim cases (copied into every case by the harness).

    from manim import *
    from runtime_manim import A, at, NarratedScene

    class Direct(NarratedScene):
        def construct(self):
            at(self, A["s1"])          # scene clock jumps to the measured onset of [[s1]]
            self.play(Write(title))
            at(self, A["hl:key"])
            ...

A["s3"] is the measured start time (seconds) of sentence [[s3]], A["hl:name"]
that of a highlight anchor and A["end"] the narration length. NarratedScene
attaches the voiceover and pads the scene to the narration length + 1 s.
"""
from __future__ import annotations

import json
import os

from manim import Scene, config

_HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.environ.get("ECOVID_MANIM_PROBE") == "1"

config.pixel_width = 1280
config.pixel_height = 720
config.frame_rate = 30


def _load() -> tuple[dict, dict]:
    try:
        with open(os.path.join(_HERE, "public", "narration.json"), encoding="utf-8") as f:
            narration = json.load(f)
    except OSError:
        narration = {"duration": 10.0, "anchors": {}, "sentences": []}
    table = dict(narration.get("anchors", {}))
    table["end"] = narration.get("duration", 0.0)
    return narration, table


NARRATION, A = _load()
LATE: list[dict] = []


def _anchor_name(t: float) -> str:
    for name, value in A.items():
        if abs(value - t) < 1e-6:
            return name
    return f"{t:.2f}s"


def at(scene: Scene, t: float) -> None:
    """Advance the scene clock to time t (an anchor from A) without manual wait arithmetic."""
    now = scene.ecovid_now()
    if t - now > 1e-3:
        scene.wait(t - now)
    elif now - t > 0.25:
        LATE.append({"anchor": _anchor_name(t), "late_by": round(now - t, 2)})


class NarratedScene(Scene):
    def setup(self) -> None:
        super().setup()
        self.camera.background_color = "#101318"

    def ecovid_now(self) -> float:
        return float(self.renderer.time)

    def tear_down(self) -> None:
        target = float(NARRATION.get("duration", 0.0)) + 1.0
        gap = target - self.ecovid_now()
        if gap > 1e-3:
            self.wait(gap)
        wav = os.path.join(_HERE, "public", "narration.wav")
        if os.path.exists(wav) and not PROBE:
            self.add_sound(wav, time_offset=-self.ecovid_now())
        super().tear_down()
