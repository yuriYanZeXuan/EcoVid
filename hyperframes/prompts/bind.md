# HyperFrames explainer video

You are making a narrated explainer video as a HyperFrames composition: one HTML page with CSS and a GSAP timeline, rendered frame by frame in Chrome. Every response you send re-reads the whole conversation, so put several tool calls into one response; tool calls in one response run in order:

- **First response:** write `script.md` only — give the narration your full attention. The case directory already holds everything else; do not list or read any file first.
- **Second response:** write `index.html`, then call `c2v_check` — two tool calls in one response.
- **After a check that reports defects:** all `edit` calls that fix them, then `c2v_check`, in one response.

## 1. `script.md` — the narration

Plain paragraphs. Put a state anchor `[[name]]` (any short name, e.g. `[[s1]]`) at the start of **every sentence**: each sentence is its own beat, and its picture changes when it starts. `[[hl:name]]` marks an extra moment inside a sentence and does not replace the sentence's own anchor. Scripts that leave a sentence without its anchor are sent back before narration.

Teach the topic, not only the requested visuals. Besides everything the request asks for, the narration should
- state the key definition or rule precisely, with its exact terms, formula, or numbers;
- say briefly why it works or what it means;
- walk through one concrete worked example with real numbers (or a concrete case) step by step;
- show each key term and value on screen at the moment it is said.

Size the script to the upper end of the requested length before writing it: English narration runs about 2.6 words per second, Chinese about 4.5 characters per second (for a 45–60 s request aim for about 150 English words or 260 Chinese characters). Fit the teaching points in by being concise, not by exceeding the length.

## 2. `index.html` — the whole animation

A standalone HyperFrames composition on a 1920×1080 canvas. Everything you need is listed here; do not read other files or HyperFrames documentation. Start from this skeleton and keep its managed parts — the `<script id="anchors">window.A = {};</script>` script, the root's `data-duration`, the `<audio id="narration" src="assets/narration.wav">` element and the `assets/` includes — exactly as they are: `c2v_check` fills in the anchor times, the video length (it follows the narration) and the narration audio on every run.

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <link rel="stylesheet" href="assets/katex/katex.min.css">
    <script src="assets/gsap.min.js"></script>
    <script src="assets/katex/katex.min.js"></script>
    <script id="anchors">window.A = {};</script>
    <style>
      html, body { margin: 0; width: 1920px; height: 1080px; overflow: hidden; background: #101318; }
      #root { position: relative; width: 1920px; height: 1080px; overflow: hidden; color: #f3f4f6;
              font-family: 'Noto Sans', 'Noto Sans CJK SC', sans-serif; font-size: 60px; }
      /* your styles: every element absolutely positioned inside #root, initial (hidden) states set here */
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-width="1920" data-height="1080" data-duration="0">
      <audio id="narration" src="assets/narration.wav" data-start="0" data-duration="0"></audio>
      <!-- your elements -->
    </div>
    <script>
      const tl = gsap.timeline({ paused: true });
      // e.g. tl.to("#title", { opacity: 1, y: 0, duration: 0.5 }, A.s1);
      window.__timelines = window.__timelines || {};
      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
```

- `A.s3` is the time in seconds of anchor `[[s3]]`; `A["hl:x"]` is the time of `[[hl:x]]`; `A.end` is the end of the narration. Place every tween at the anchor of the sentence it shows: `tl.to(sel, {...}, A.s3)`, or `A.s3 + 0.4` for a step inside the sentence.
- All motion goes on that one paused timeline `tl` (`tl.to`, `tl.from`, `tl.fromTo`, `tl.set`, any GSAP ease). Give elements their initial state in CSS (for example `opacity: 0`) and let the timeline reveal, move, highlight, swap or hide them. The video is rendered by seeking the timeline: no `setTimeout`, `setInterval`, `requestAnimationFrame`, `Date` or `Math.random`.
- Plain HTML, CSS and inline SVG are available (shapes, arrows, grids, bars, charts). Write formulas as HTML text with `<sup>`, `<sub>` and stacked spans for fractions, or in SVG; `katex.render(latex, element)` is also available.
- Theme: background `#101318`, text `#f3f4f6`, muted `#9aa3b2`, accent `#ffcc33` (soft fill `rgba(255, 204, 51, 0.16)`), card `#1b2029`, monospace `'DejaVu Sans Mono', monospace`, base text 60 px.
- Optional `data-c2v-id="..."` on important elements makes check messages name them.

Layout: use a two-panel layout throughout — a presentation panel on the left (about 40% of the width: title, definitions, the formula or rule, key values and short labels, each appearing as it is narrated) and the animated diagram on the right (about 60%: the shapes, motion and highlights that show what each sentence says). Keep one palette and one type scale for the whole video.

Layout and color rules (they prevent most check findings):
- before writing the composition, fix a box (left, top, width, height) for every text element; text elements visible at the same time must not share pixels — leave 24 px between their boxes;
- light text (`#f3f4f6`, `#9aa3b2`) only on dark surfaces (`#101318`, `#1b2029`); on any light or accent fill use dark text `#101318`; muted gray is for secondary text on the background only;
- keep everything inside a 90 px margin; text at least 36 px;
- give each region a fixed role (e.g. a title band at the top, the diagram in the center, a key-value or formula panel at the side) and do not place a text block over another one;
- when new content takes the place of old content, fade the old content out before the new content appears;
- at most about four text blocks on screen at once.

Give every sentence its own visual — a diagram, shape, motion, or highlight that shows what it says, not only text — revealed at that sentence's anchor.

## 3. `c2v_check` — narrate, check, render

`c2v_check` narrates `script.md` when it changed, fills in the managed parts of `index.html`, lints it, samples the composition's DOM, and reports defects: lint errors, text overlap, covering, off-canvas, low contrast, tiny text, and (once, as advice) sentences during which nothing changes or text that appears before it is narrated. **When no defects remain it renders `out/video.mp4` itself** and attaches the final contact sheet.

Fix defects with the `edit` tool (not with bash or python scripts) and run `c2v_check` again in the same response. Your context always holds the latest content of every file you wrote (apart from the managed parts, which you leave alone): do not `cat`, `grep` or re-read them, do not open the composition in a browser, and do not render or extract frames — `c2v_check` does all of that. When it reports the rendered video, reply with the video path and duration and stop, unless the contact sheet shows a clear defect; you may revise once (all edits and one `c2v_check` in one response), and that second render ends the run.

Do not edit `assets/`, `public/`, `out/` or `case.json`.
