// Rendering carriers. Each carrier knows which file the agent authors, how to
// type-check it, how to probe its structured scene layout into logs/probe.json
// (the shared format read by core.probe_report) and how to render out/video.mp4.
import fs from 'node:fs';
import path from 'node:path';

export type RunResult = {code: number; stdout: string; stderr: string};
export type Runner = (cmd: string, args: string[], cwd: string, timeoutMs: number, signal?: AbortSignal) => Promise<RunResult>;

export type StepResult = {ok: boolean; error?: string; seconds?: number; frames?: number};

export interface Carrier {
  name: string;
  source: string;
  protectedPaths: string[];
  // Harness runtime the manual-timing baseline must not read (it would leak symbolic timing).
  baselineHidden: string[];
  placeholderMarker: string;
  syncRuntime(dir: string): void;
  typecheck(dir: string, run: Runner, signal?: AbortSignal): Promise<string | null>;
  usedAnchors(dir: string): string[];
  probe(dir: string, hz: string, run: Runner, signal?: AbortSignal): Promise<StepResult>;
  render(dir: string, narrationBound: boolean, run: Runner, signal?: AbortSignal): Promise<StepResult>;
}

export type CarrierEnv = {ECOVID: string; NODE: string; PY: string};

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

export const remotion = ({ECOVID, NODE}: CarrierEnv): Carrier => {
  const tsc = path.join(ECOVID, 'remotion', 'node_modules', 'typescript', 'bin', 'tsc');
  return {
    name: 'remotion',
    source: 'src/Direct.tsx',
    protectedPaths: ['src/runtime/', 'src/Root.tsx', 'src/index.ts', 'node_modules', 'package.json', 'tsconfig.json', 'remotion.config.ts'],
    baselineHidden: ['src/runtime', 'src/Root.tsx'],
    placeholderMarker: 'Placeholder',
    syncRuntime(dir) {
      const tpl = path.join(ECOVID, 'template');
      if (!fs.existsSync(path.join(dir, 'src'))) {
        return;
      }
      fs.cpSync(path.join(tpl, 'src', 'runtime'), path.join(dir, 'src', 'runtime'), {recursive: true, force: true});
      for (const f of ['src/Root.tsx', 'src/index.ts', 'tsconfig.json', 'remotion.config.ts']) {
        fs.copyFileSync(path.join(tpl, f), path.join(dir, f));
      }
      const nm = path.join(dir, 'node_modules');
      if (!fs.existsSync(nm)) {
        fs.symlinkSync(path.join(ECOVID, 'remotion', 'node_modules'), nm);
      }
    },
    async typecheck(dir, run, signal) {
      const r = await run(NODE, [tsc, '--noEmit', '-p', 'tsconfig.json', '--pretty', 'false'], dir, 180000, signal);
      if (r.code === 0) {
        return null;
      }
      const lines = (r.stdout + r.stderr).split('\n').filter((l) => l.trim() && !l.includes('node_modules/'));
      return `TYPECHECK FAILED (fix these before the layout can be probed):\n${lines.slice(0, 25).join('\n')}`;
    },
    usedAnchors(dir) {
      const src = fs.existsSync(path.join(dir, 'src', 'Direct.tsx')) ? fs.readFileSync(path.join(dir, 'src', 'Direct.tsx'), 'utf8') : '';
      const used = new Set<string>();
      // Only literal anchors are checked; computed ones (`s${i}`, variables) are resolved at render time.
      for (const re of [/\b(?:at|until)\s*=\s*\{?\s*(["'`])([^"'`$]+)\1/g, /\buse(?:At|AnchorFrame)\(\s*(["'`])([^"'`$]+)\1/g]) {
        for (const m of src.matchAll(re)) {
          used.add(m[2]);
        }
      }
      return [...used];
    },
    async probe(dir, hz, run, signal) {
      const r = await run(NODE, [path.join(ECOVID, 'remotion', 'check_direct.mjs'), dir, '--hz', hz, '--visual', '--narration'], dir, 600000, signal);
      const res = lastJson(r.stdout);
      return res?.ok ? {ok: true, frames: res.received} : {ok: false, error: `${res?.stage ?? 'probe'}: ${clip(res?.error ?? r.stderr)}`};
    },
    async render(dir, narrationBound, run, signal) {
      const args = [path.join(ECOVID, 'remotion', 'render_direct.mjs'), dir];
      if (narrationBound) {
        args.push('--narration');
      }
      const r = await run(NODE, args, dir, 1800000, signal);
      const res = lastJson(r.stdout);
      return res?.ok ? {ok: true, seconds: res.seconds, frames: res.durationInFrames} : {ok: false, error: clip(res?.error ?? r.stderr)};
    },
  };
};

const REGISTRY: Record<string, (env: CarrierEnv) => Carrier> = {remotion};

export const registerCarrier = (name: string, make: (env: CarrierEnv) => Carrier) => {
  REGISTRY[name] = make;
};

export const carrierOf = (dir: string, env: CarrierEnv): Carrier => {
  let name = 'remotion';
  try {
    name = JSON.parse(fs.readFileSync(path.join(dir, 'case.json'), 'utf8')).carrier || 'remotion';
  } catch {
    // default carrier
  }
  const make = REGISTRY[name];
  if (!make) {
    throw new Error(`carrier "${name}" is not available in this checkout`);
  }
  return make(env);
};
