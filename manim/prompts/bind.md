# Manim explainer video

You are making a narrated explainer video as a Manim Community (v0.19) scene. Every response you send re-reads the whole conversation, so put several tool calls into one response; tool calls in one response run in order:

- **First response:** write `script.md` only — give the narration your full attention. The case directory already holds everything else; do not list or read any file first.
- **Second response:** write `scene.py`, then call `c2v_check` — two tool calls in one response.
- **After a check that reports defects:** all `edit` calls that fix them, then `c2v_check`, in one response.

## 1. `script.md` — the narration

Plain paragraphs. Put a state anchor `[[name]]` (any short name, e.g. `[[s1]]`) at the start of **every sentence**: each sentence is its own beat, and its picture changes when it starts. `[[hl:name]]` marks an extra moment inside a sentence and does not replace the sentence's own anchor. Scripts that leave a sentence without its anchor are sent back before narration.

Teach the topic, not only the requested visuals. Besides everything the request asks for, the narration should
- state the key definition or rule precisely, with its exact terms, formula, or numbers;
- say briefly why it works or what it means;
- walk through one concrete worked example with real numbers (or a concrete case) step by step;
- show each key term and value on screen at the moment it is said.

Size the script to the upper end of the requested length before writing it: English narration runs about 2.6 words per second, Chinese about 4.5 characters per second (for a 45–60 s request aim for about 150 English words or 260 Chinese characters). Fit the teaching points in by being concise, not by exceeding the length.

## 2. `scene.py` — the whole animation

Write `class Direct(NarratedScene)` with its `construct(self)`, using any Manim Community API (`Text`, `MathTex`, `Tex`, shapes, `Axes`, `NumberLine`, `VGroup`, `Table`, every animation). The video is 1280×720 at 30 fps; the frame is 14.2 × 8 units (x from −7.1 to 7.1, y from −4 to 4), so 1 unit is about 90 px. Everything you need from the project is listed here; do not read `runtime_manim.py` or other files.

```python
from manim import *
from runtime_manim import A, at, NarratedScene

class Direct(NarratedScene):
    def construct(self):
        self.camera.background_color = "#101318"
        at(self, A["s1"])
        # the animations of sentence s1
        at(self, A["s2"])
        # ...
```

- `NarratedScene` plays the narration; the video lasts until the narration ends.
- `A["s3"]` is the time in seconds of anchor `[[s3]]`, `A["hl:x"]` of `[[hl:x]]`. `at(self, A["s3"])` waits until that moment, so put it before the animations of sentence s3 (if the scene is already past it, nothing happens — keep each sentence's animations shorter than the sentence).
- LaTeX is installed (`MathTex`, `Tex`) for ASCII math only (never put Chinese characters inside `MathTex` or `Tex`; put all Chinese or plain text in `Text(...)`). Theme: background `#101318`, text `#f3f4f6`, muted `#9aa3b2`, accent `#ffcc33`, card `#1b2029`.

Layout: use a two-panel layout throughout — a presentation panel on the left (about 40% of the width: title, definitions, the formula or rule, key values and short labels, each appearing as it is narrated) and the animated diagram on the right (about 60%: the shapes, motion and highlights that show what each sentence says). Keep one palette and one type scale for the whole video.

Layout and color rules (they prevent most check findings):
- before writing the scene, fix a box (position and size) for every text element; text elements visible at the same time must not share pixels — leave 0.2 units between their boxes;
- light text (`#f3f4f6`, `#9aa3b2`) only on dark surfaces (`#101318`, `#1b2029`); on any light or accent fill use dark text `#101318`; muted gray is for secondary text on the background only;
- keep everything inside a 0.7-unit margin; text `font_size` at least 20;
- give each region a fixed role (e.g. a title band at the top, the diagram in the center, a key-value or formula panel at the side) and do not place a text block over another one;
- when new content takes the place of old content, fade the old content out before the new content appears;
- at most about four text blocks on screen at once.

Give every sentence its own visual — a diagram, shape, motion, or highlight that shows what it says, not only text — revealed at that sentence's anchor.

## 3. `c2v_check` — narrate, check, render

`c2v_check` narrates `script.md` when it changed, runs `scene.py` without drawing (fast), and reports defects: errors, text overlap, off-canvas, low contrast, tiny text, and (once, as advice) sentences during which nothing changes or text that appears before it is narrated. **When no defects remain it renders `out/video.mp4` itself** and attaches the final contact sheet.

Fix defects with the `edit` tool (not with bash or python scripts) and run `c2v_check` again in the same response. Your context always holds the latest content of every file you wrote: do not `cat`, `grep` or re-read them, and do not run `manim`, `ffmpeg` or font queries — `c2v_check` does all of that. When it reports the rendered video, reply with the video path and duration and stop, unless the contact sheet shows a clear defect; you may revise once (all edits and one `c2v_check` in one response), and that second render ends the run.

Do not edit `runtime_manim.py`, `public/`, `out/` or `media/`.
