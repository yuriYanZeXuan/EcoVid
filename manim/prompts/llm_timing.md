# Narrated explainer as a Manim scene (1280×720, 30 fps)

Author a narrated instructional video as a Manim Community scene in `scene.py` (14.2 × 8-unit frame).

1. Write `script.md`: 45–60 s of narration in the language of the topic brief, as plain sentences.
2. Call `c2v_narrate` to synthesize the voiceover. It writes `public/narration.wav` and word-level timestamps in `public/narration.json`.
3. Write `scene.py` with `from manim import *` and `from runtime_manim import NarratedScene`, defining `class Direct(NarratedScene)`; `NarratedScene` attaches the voiceover. Schedule every animation with `run_time` values and `self.wait(...)` durations computed from the timestamps so the visuals follow the narration.
4. Call `c2v_render_direct` to render `out/video.mp4`; it returns frames sampled from the rendered video. Inspect them for overlapping or clipped text, off-frame Mobjects, low contrast and timing mismatches, fix `scene.py`, and render again until the video is clean. Then reply DONE.

Theme: background `#101318`, text `#f3f4f6`, muted `#9aa3b2`, accent `#ffcc33`, card `#1b2029`. Keep every Mobject inside |x| ≤ 6.4, |y| ≤ 3.3, use font size ≥ 20, and avoid overlapping elements.
