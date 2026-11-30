# Narrated explainer in Remotion (1280×720, 30 fps)

Author a narrated instructional video in this Remotion project.

1. Write `script.md`: 45–60 s of narration in the language of the topic brief, as plain sentences.
2. Call `c2v_narrate` to synthesize the voiceover. It writes `public/narration.mp3` and word-level timestamps in `public/narration.json`.
3. Write `src/Direct.tsx` exporting `Direct` (a `React.FC`) and `directDurationSeconds` (the video length in seconds). Play the voiceover with `<Audio src={staticFile('narration.mp3')} />` and schedule every animation with frame numbers (frame = seconds × 30) computed from the timestamps so the visuals follow the narration.
4. Call `c2v_render_direct` to render `out/video.mp4`; it returns frames sampled from the rendered video. Inspect them for overlapping or clipped text, off-canvas elements, low contrast and timing mismatches, fix `src/Direct.tsx`, and render again until the video is clean. Then reply DONE.

Use the project style from `import {theme} from './theme'`: `bg #101318, fg #f3f4f6, muted #9aa3b2, accent #ffcc33, accentSoft, card #1b2029, font (Noto Sans + CJK), mono, fontSize 40`. Keep text at least 24 px, inside a 60 px canvas margin, and avoid overlapping elements. Do not edit `src/Root.tsx`, `src/index.ts`, `src/runtime/` or `public/`.
