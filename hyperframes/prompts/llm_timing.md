# Narrated explainer as a HyperFrames composition (1920×1080, 30 fps)

Author a narrated instructional video as a standalone HyperFrames HTML/CSS/SVG + GSAP composition in `index.html`.

1. Write `script.md`: 45–60 s of narration in the language of the topic brief, as plain sentences.
2. Call `c2v_narrate` to synthesize the voiceover. It writes `public/narration.wav` (served as `assets/narration.wav`) and word-level timestamps in `public/narration.json`.
3. Write `index.html`: keep `<div id="root" data-composition-id="main" data-width="1920" data-height="1080" data-duration="…">` with `<audio id="narration" src="assets/narration.wav">` inside, set `data-duration` to the video length in seconds, and register one paused GSAP timeline as `window.__timelines["main"]`. Place every tween at the time in seconds computed from the timestamps so the visuals follow the narration.
4. Call `c2v_render_direct` to render `out/video.mp4`; it returns frames sampled from the rendered video. Inspect them for overlapping or clipped text, off-canvas elements, low contrast and timing mismatches, fix `index.html`, and render again until the video is clean. Then reply DONE.

Theme: background `#101318`, text `#f3f4f6`, muted `#9aa3b2`, accent `#ffcc33` (soft fill `rgba(255, 204, 51, 0.16)`), card `#1b2029`, monospace `'DejaVu Sans Mono', monospace`, base text 60 px. Keep text at least 36 px, inside a 90 px canvas margin, and avoid overlapping elements.
