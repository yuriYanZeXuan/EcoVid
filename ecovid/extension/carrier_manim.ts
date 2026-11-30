// Manim carrier: a Manim Community scene (scene.py, class Direct(NarratedScene),
// 1280x720 at 30 fps on a 14.2 x 8 unit frame). The harness copies the timing
// runtime (runtime_manim.py: A, at, NarratedScene) into the case, probes the
// scene in a dry run without rasterizing pixels and renders with `manim render`.
import fs from 'node:fs';
import path from 'node:path';
import type {Carrier, CarrierEnv} from './carriers.ts';

const lastJson = (s: string): Record<string, any> | null => {
  for (const l of s.trim().split('\n').reverse()) {
    try {
      return JSON.parse(l);
    } catch {
      // keep looking
    }
  }
  return null;
};

const clip = (s: string, lines = 16): string => s.trim().split('\n').slice(0, lines).join('\n');

export const manim = ({ECOVID, PY}: CarrierEnv): Carrier => {
  const MN = path.join(path.dirname(ECOVID), 'manim');
  const script = (name: string) => path.join(MN, 'harness', name);
  return {
    name: 'manim',
    source: 'scene.py',
    protectedPaths: ['runtime_manim.py', 'media/'],
    baselineHidden: ['runtime_manim.py'],
    placeholderMarker: 'Placeholder',
    syncRuntime(dir) {
      fs.copyFileSync(path.join(MN, 'runtime_manim.py'), path.join(dir, 'runtime_manim.py'));
    },
    async typecheck(dir, run, signal) {
      const r = await run(PY, [script('lint_manim.py'), dir], dir, 60000, signal);
      const res = lastJson(r.stdout);
      if (res?.ok) {
        return null;
      }
      const errors: string[] = res?.errors ?? [clip(r.stderr)];
      return `SCENE.PY CHECK FAILED (fix these before the layout can be probed):\n${errors.map((e) => `- ${e}`).join('\n')}`;
    },
    usedAnchors(dir) {
      const src = fs.existsSync(path.join(dir, 'scene.py')) ? fs.readFileSync(path.join(dir, 'scene.py'), 'utf8') : '';
      return [...src.matchAll(/\bA\[\s*["']([^"']+)["']\s*\]/g)].map((m) => m[1]);
    },
    async probe(dir, hz, run, signal) {
      const r = await run(PY, [script('probe_manim.py'), dir, '--hz', hz], dir, 900000, signal);
      const res = lastJson(r.stdout);
      return res?.ok ? {ok: true, frames: res.sampled} : {ok: false, error: `${res?.stage ?? 'probe'}: ${clip(res?.error ?? r.stderr)}`};
    },
    async render(dir, _narrationBound, run, signal) {
      const r = await run(PY, [script('render_manim.py'), dir], dir, 3600000, signal);
      const res = lastJson(r.stdout);
      return res?.ok ? {ok: true, seconds: res.seconds, frames: res.durationInFrames} : {ok: false, error: clip(res?.error ?? r.stderr)};
    },
  };
};
