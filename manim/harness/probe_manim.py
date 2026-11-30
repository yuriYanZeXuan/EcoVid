"""Dry-run layout probe for a Manim case.

usage: python probe_manim.py <caseDir> [--hz 8] [--out logs/probe.json]

Executes scene.py without rasterizing any pixels: play() and wait() are replaced
by a clock that steps every animation to the sampled times, and at each sample the
structured scene layout G_t (mobject boxes in 1280x720 pixels, stacking order,
fill/stroke styling, font sizes) is recorded in the shared probe format read by
core.probe_report. Anchors whose animations start late (at() reached after the
speech onset) are reported as timing defects.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import sys
import time
import traceback

W, H, FPS = 1280, 720, 30
MIN_FONT = 20


def fail(out: str, stage: str, error: str) -> int:
    payload = {"ok": False, "stage": stage, "error": error}
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1)
    print(json.dumps(payload))
    return 2


def scene_trace(scene_path: str) -> str:
    lines = traceback.format_exc().splitlines()
    keep = []
    for i, line in enumerate(lines):
        if scene_path in line or "scene.py" in line:
            keep.append(line.strip())
            if i + 1 < len(lines):
                keep.append("  " + lines[i + 1].strip())
    keep.append(lines[-1] if lines else "unknown error")
    return "\n".join(keep[-12:])


def make_probe(base, hz: float):
    from manim import DecimalNumber, ImageMobject, SingleStringMathTex, Text, MarkupText, Paragraph, VMobject, Wait, config

    text_types = (Text, MarkupText, Paragraph, SingleStringMathTex, DecimalNumber)
    fw, fh = float(config.frame_width), float(config.frame_height)

    def to_px(x0, y0, x1, y1):
        px0 = (x0 + fw / 2) * W / fw
        px1 = (x1 + fw / 2) * W / fw
        py0 = (fh / 2 - y1) * H / fh
        py1 = (fh / 2 - y0) * H / fh
        return px0, py0, max(0.0, px1 - px0), max(0.0, py1 - py0)

    def hexcolor(c) -> str | None:
        try:
            return c.to_hex()[:7].lower()
        except Exception:
            return None

    def text_of(m) -> str:
        for attr in ("original_text", "text", "tex_string"):
            v = getattr(m, attr, None)
            if isinstance(v, str) and v.strip():
                return " ".join(v.split())
        if isinstance(m, DecimalNumber):
            return str(getattr(m, "number", ""))
        return type(m).__name__

    def opacities(m) -> tuple[float, float]:
        fill = stroke = 0.0
        for sm in m.family_members_with_points():
            try:
                fill = max(fill, float(sm.get_fill_opacity()))
            except Exception:
                pass
            try:
                if float(sm.get_stroke_width()) > 0:
                    stroke = max(stroke, float(sm.get_stroke_opacity()))
            except Exception:
                pass
        return fill, stroke

    class Probe(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._ecovid_t = 0.0
            self._ecovid_next = 0.0
            self._ecovid_frames: list[dict] = []
            self._ecovid_ids: dict[int, int] = {}

        def ecovid_now(self) -> float:
            return self._ecovid_t

        def add_sound(self, *args, **kwargs):
            return None

        def _ecovid_key(self, m, kind: str, text: str) -> str:
            seq = self._ecovid_ids.setdefault(id(m), len(self._ecovid_ids))
            return f"{type(m).__name__}#{seq}|{kind}|{text[:24]}"

        def _ecovid_snapshot(self, t: float) -> None:
            found: list[tuple[str, object]] = []

            def walk(m):
                if isinstance(m, text_types):
                    found.append(("text", m))
                    return
                if isinstance(m, ImageMobject):
                    found.append(("img", m))
                    return
                if isinstance(m, VMobject) and len(m.points) > 0:
                    found.append(("shape", m))
                for sm in m.submobjects:
                    walk(sm)

            for top in list(self.mobjects) + list(getattr(self, "foreground_mobjects", [])):
                walk(top)
            items = []
            for order, (kind, m) in enumerate(found):
                try:
                    if kind == "shape":
                        pts = m.points
                        x0, x1 = float(pts[:, 0].min()), float(pts[:, 0].max())
                        y0, y1 = float(pts[:, 1].min()), float(pts[:, 1].max())
                    else:
                        x0, x1 = float(m.get_left()[0]), float(m.get_right()[0])
                        y0, y1 = float(m.get_bottom()[1]), float(m.get_top()[1])
                except Exception:
                    continue
                x, y, w, h = to_px(x0, y0, x1, y1)
                fill, stroke = opacities(m) if kind != "img" else (1.0, 0.0)
                o = max(fill, stroke) if kind != "text" else max(fill, stroke)
                if o < 0.02 or (w < 0.5 and h < 0.5):
                    continue
                text = text_of(m) if kind == "text" else ""
                item = {
                    "i": len(items),
                    "k": kind,
                    "n": f'{type(m).__name__} "{text[:24]}"' if kind == "text" else type(m).__name__,
                    "key": self._ecovid_key(m, kind, text),
                    "x": round(x * 2) / 2,
                    "y": round(y * 2) / 2,
                    "w": round(w * 2) / 2,
                    "h": round(h * 2) / 2,
                    "o": round(o, 2),
                    "z": (int(getattr(m, "z_index", 0)) * 100000) + order,
                }
                if kind == "text":
                    item["s"] = text[:40]
                    fs = getattr(m, "font_size", None)
                    if fs is not None:
                        item["fs"] = round(float(fs), 1)
                    item["c"] = hexcolor(m.get_color())
                else:
                    item["solid"] = fill * 1.0 >= 0.35 or kind == "img"
                    if kind == "shape" and fill > 0.02:
                        item["bg"] = hexcolor(m.get_fill_color())
                items.append(item)

            base_bg = hexcolor(config.background_color) or "#000000"
            texts = [it for it in items if it["k"] == "text"]
            solids = [it for it in items if it["k"] != "text" and it.get("solid")]
            for t_it in texts:
                ta = t_it["w"] * t_it["h"]
                cx, cy = t_it["x"] + t_it["w"] / 2, t_it["y"] + t_it["h"] / 2
                below = [s for s in solids if s["z"] < t_it["z"] and s["x"] <= cx <= s["x"] + s["w"] and s["y"] <= cy <= s["y"] + s["h"]]
                t_it["bg"] = max(below, key=lambda s: s["z"]).get("bg", base_bg) if below else base_bg
                best = None
                for s in solids:
                    if s["z"] <= t_it["z"] or ta <= 0:
                        continue
                    ix = max(0.0, min(t_it["x"] + t_it["w"], s["x"] + s["w"]) - max(t_it["x"], s["x"]))
                    iy = max(0.0, min(t_it["y"] + t_it["h"], s["y"] + s["h"]) - max(t_it["y"], s["y"]))
                    frac = ix * iy / ta
                    if frac > 0.15 and (best is None or frac > best[1]):
                        best = (s["i"], round(frac, 2))
                if best:
                    t_it["occ"] = list(best)
            self._ecovid_frames.append({"f": int(round(t * FPS)), "t": round(t, 3), "W": W, "H": H, "bg": base_bg, "items": items})

        def _ecovid_advance(self, run_time: float, step) -> None:
            start = self._ecovid_t
            end = start + run_time
            while self._ecovid_next < end - 1e-9:
                local = self._ecovid_next - start
                step(local)
                self._ecovid_snapshot(self._ecovid_next)
                self._ecovid_next = round(self._ecovid_next + 1.0 / hz, 6)
            self._ecovid_t = end

        def play(self, *args, **kwargs):
            kwargs.pop("subcaption", None)
            kwargs.pop("subcaption_duration", None)
            kwargs.pop("subcaption_offset", None)
            compiled = self.compile_animation_data(*args, **kwargs)
            run_time = float(self.duration)
            if compiled is None:
                self._ecovid_advance(run_time, lambda local: None)
                return
            static_wait = len(self.animations) == 1 and isinstance(self.animations[0], Wait)
            if static_wait:
                last = {"t": 0.0}

                def tick(local):
                    self.update_mobjects(local - last["t"])
                    last["t"] = local

                self._ecovid_advance(run_time, tick)
                return
            self.begin_animations()
            self._ecovid_advance(run_time, lambda local: self.update_to_time(max(local, 1e-6)))
            for animation in self.animations:
                animation.finish()
                animation.clean_up_from_scene(self)
            self.update_mobjects(0)

        def wait(self, duration=1.0, stop_condition=None, frozen_frame=None):
            if duration <= 0:
                return
            self.play(Wait(run_time=duration, stop_condition=stop_condition, frozen_frame=frozen_frame))

    return Probe


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case_dir")
    ap.add_argument("--hz", type=float, default=8.0)
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    case_dir = os.path.abspath(a.case_dir)
    out = os.path.abspath(a.out or os.path.join(case_dir, "logs", "probe.json"))
    scene_path = os.path.join(case_dir, "scene.py")
    os.environ["ECOVID_MANIM_PROBE"] = "1"
    sys.path.insert(0, case_dir)
    os.chdir(case_dir)
    started = time.time()
    try:
        from manim import config

        config.media_dir = os.path.join(case_dir, ".cache", "media_probe")
        config.disable_caching = True
        config.verbosity = "ERROR"
        import runtime_manim

        spec = importlib.util.spec_from_file_location("ecovid_case_scene", scene_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:
        return fail(out, "import", scene_trace(scene_path))
    base = getattr(module, "Direct", None)
    if base is None:
        return fail(out, "import", "scene.py must define class Direct(NarratedScene)")
    try:
        scene = make_probe(base, a.hz)()
        scene.setup()
        scene.construct()
        scene.tear_down()
    except Exception:
        return fail(out, "construct", scene_trace(scene_path))
    narration = runtime_manim.NARRATION
    late = [x for x in runtime_manim.LATE if x["late_by"] > 0.5]
    payload = {
        "ok": True,
        "carrier": "manim",
        "fps": FPS,
        "width": W,
        "height": H,
        "durationInFrames": int(math.ceil(scene.ecovid_now() * FPS)),
        "seconds": scene.ecovid_now(),
        "hz": a.hz,
        "min_font": MIN_FONT,
        "sampled": len(scene._ecovid_frames),
        "received": len(scene._ecovid_frames),
        "narration": {"duration": narration.get("duration"), "sentences": narration.get("sentences", [])},
        "extra_defects": [
            f"TIMING @ {x['anchor']}: the animations for {x['anchor']} start {x['late_by']:.1f}s after its speech onset "
            "because earlier animations run too long; shorten run_time values before it"
            for x in late
        ],
        "pageErrors": [],
        "elapsed": round(time.time() - started, 2),
        "frames": scene._ecovid_frames,
    }
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    print(json.dumps({"ok": True, "out": out, "sampled": payload["sampled"], "seconds": payload["seconds"], "elapsed": payload["elapsed"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
