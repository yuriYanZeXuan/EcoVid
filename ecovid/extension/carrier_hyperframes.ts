// HyperFrames carrier: a standalone HTML/CSS/SVG + GSAP composition (index.html,
// 1920x1080 at 30 fps). The harness fills window.A with the measured anchors,
// probes the paused timeline at the feedback rate and renders with the
// HyperFrames CLI.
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

export const hyperframes = ({ECOVID, NODE}: CarrierEnv): Carrier => {
  const HF = path.join(path.dirname(ECOVID), 'hyperframes');
  const script = (name: string) => path.join(HF, 'harness', name);
  return {
    name: 'hyperframes',
    source: 'index.html',
    protectedPaths: ['assets/gsap.min.js', 'assets/katex', 'assets/narration.wav', 'node_modules'],
    baselineHidden: [],
    placeholderMarker: 'Placeholder',
    syncRuntime(dir) {
      const nm = path.join(HF, 'node_modules');
      const assets = path.join(dir, 'assets');
      fs.mkdirSync(path.join(assets, 'katex'), {recursive: true});
      fs.copyFileSync(path.join(nm, 'gsap', 'dist', 'gsap.min.js'), path.join(assets, 'gsap.min.js'));
      for (const f of ['katex.min.js', 'katex.min.css']) {
        fs.copyFileSync(path.join(nm, 'katex', 'dist', f), path.join(assets, 'katex', f));
      }
      fs.cpSync(path.join(nm, 'katex', 'dist', 'fonts'), path.join(assets, 'katex', 'fonts'), {recursive: true});
    },
    async typecheck(dir, run, signal) {
      const r = await run(NODE, [script('lint_hf.mjs'), dir], dir, 120000, signal);
      const res = lastJson(r.stdout);
      if (res?.ok) {
        return null;
      }
      const errors: string[] = res?.errors ?? [clip(r.stderr)];
      return `INDEX.HTML CHECK FAILED (fix these before the layout can be probed):\n${errors.map((e) => `- ${e}`).join('\n')}`;
    },
    usedAnchors(dir) {
      const html = fs.existsSync(path.join(dir, 'index.html')) ? fs.readFileSync(path.join(dir, 'index.html'), 'utf8') : '';
      const body = html.replace(/<script\s+id=["']anchors["'][^>]*>[\s\S]*?<\/script>/, '');
      const used = new Set<string>();
      for (const m of body.matchAll(/\bA\.(s\d+|end)\b/g)) {
        used.add(m[1]);
      }
      for (const m of body.matchAll(/\bA\[\s*(["'`])([^"'`$]+)\1\s*\]/g)) {
        used.add(m[2]);
      }
      return [...used];
    },
    async probe(dir, hz, run, signal) {
      const r = await run(NODE, [script('check_hf.mjs'), dir, '--hz', hz], dir, 600000, signal);
      const res = lastJson(r.stdout);
      return res?.ok ? {ok: true, frames: res.sampled} : {ok: false, error: `${res?.stage ?? 'probe'}: ${clip(res?.error ?? r.stderr)}`};
    },
    async render(dir, narrationBound, run, signal) {
      const args = [script('render_hf.mjs'), dir];
      if (!narrationBound) {
        args.push('--manual');
      }
      const r = await run(NODE, args, dir, 1800000, signal);
      const res = lastJson(r.stdout);
      return res?.ok ? {ok: true, seconds: res.seconds, frames: res.durationInFrames} : {ok: false, error: clip(res?.error ?? r.stderr)};
    },
  };
};
