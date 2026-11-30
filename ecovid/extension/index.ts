// EcoVid harness extension for PiAgent.
//
// ECOVID_MODE=bind        EcoVid: symbolic TTS timing binding + geometry-aware feedback
//                         (tool c2v_check) + cache-aware epoch compaction.
// ECOVID_MODE=llm_timing  Agent-VLM baseline: manual frame timing (c2v_narrate) and
//                         screenshot inspection of rendered frames (c2v_render_direct).
import type {ExtensionAPI} from '@earendil-works/pi-coding-agent';
import {Type} from 'typebox';
import {spawn} from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {carrierOf, registerCarrier, type Carrier, type RunResult} from './carriers.ts';
import {hyperframes} from './carrier_hyperframes.ts';
import {manim} from './carrier_manim.ts';
import {compactContext, type CompactStats} from './compact.ts';

registerCarrier('hyperframes', hyperframes);
registerCarrier('manim', manim);

const HERE = path.dirname(new URL(import.meta.url).pathname);
const ROOT = process.env.ECOVID_ROOT || path.resolve(HERE, '..', '..');
const ECOVID = path.join(ROOT, 'ecovid');
const PY = process.env.ECOVID_PYTHON || 'python3';
const NODE = process.execPath;
const MODE = process.env.ECOVID_MODE || 'bind';
const CONTEXT = process.env.ECOVID_CONTEXT || (MODE === 'bind' ? 'compact' : 'full');
const STRIDE = 4;
const WINDOW = 2;
const PROBE_HZ = '8';

// Paths every carrier reserves for the harness; carriers add their runtime files.
const PROTECTED = ['public/', 'assets/narration', 'out/', 'logs/', '.sessions/', '.cache/', 'case.json'];
const RECURSIVE = /(^|[\s;&|(])(find|du|tree|rg|locate)\b|\bls\s+-[A-Za-z]*R|\bgrep\s+-[A-Za-z]*[rR]/;
const RENDER_CMD = /remotion\s+(render|still|studio)|render_direct|check_direct|hyperframes\s+render|manim\s+(render|-q)|out\/video\.mp4/;

const harnessEnv = (): NodeJS.ProcessEnv => {
  const env = {...process.env};
  env.PYTHONPATH = env.PYTHONPATH ? `${ECOVID}:${env.PYTHONPATH}` : ECOVID;
  return env;
};

const run = (cmd: string, args: string[], cwd: string, timeoutMs: number, signal?: AbortSignal): Promise<RunResult> =>
  new Promise((resolve) => {
    const child = spawn(cmd, args, {cwd, env: harnessEnv(), stdio: ['ignore', 'pipe', 'pipe']});
    let stdout = '';
    let stderr = '';
    const timer = setTimeout(() => child.kill('SIGKILL'), timeoutMs);
    const onAbort = () => child.kill('SIGKILL');
    signal?.addEventListener('abort', onAbort, {once: true});
    child.stdout.on('data', (d) => (stdout += d));
    child.stderr.on('data', (d) => (stderr += d));
    child.on('close', (code) => {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
      resolve({code: code ?? -1, stdout, stderr});
    });
    child.on('error', (err) => {
      clearTimeout(timer);
      resolve({code: -1, stdout, stderr: String(err)});
    });
  });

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

const sha1 = (s: string): string => crypto.createHash('sha1').update(s).digest('hex');
const exists = (p: string): boolean => fs.existsSync(p);
const readText = (p: string): string => (exists(p) ? fs.readFileSync(p, 'utf8') : '');
const clip = (s: string, lines = 30): string => s.trim().split('\n').slice(0, lines).join('\n');
const carrier = (dir: string): Carrier => carrierOf(dir, {ECOVID, NODE, PY});

type State = {checks: number; renders: number; sheetShown: boolean; timingAdvised: boolean};

const statePath = (dir: string) => path.join(dir, 'logs', 'state.json');
const loadState = (dir: string): State => {
  const base = {checks: 0, renders: 0, sheetShown: false, timingAdvised: false};
  try {
    return {...base, ...JSON.parse(readText(statePath(dir)) || '{}')};
  } catch {
    return base;
  }
};
const saveState = (dir: string, st: State) => {
  fs.mkdirSync(path.join(dir, 'logs'), {recursive: true});
  fs.writeFileSync(statePath(dir), JSON.stringify(st, null, 1));
};
const logEvent = (dir: string, file: string, rec: Record<string, unknown>) => {
  fs.mkdirSync(path.join(dir, 'logs'), {recursive: true});
  fs.appendFileSync(path.join(dir, 'logs', file), JSON.stringify({ts: new Date().toISOString(), ...rec}) + '\n');
};

const caseLang = (dir: string): string => {
  try {
    return JSON.parse(readText(path.join(dir, 'case.json'))).lang || '';
  } catch {
    return '';
  }
};

const narrationPath = (dir: string) => path.join(dir, 'public', 'narration.json');
const loadNarration = (dir: string): any | null => {
  try {
    return JSON.parse(readText(narrationPath(dir)));
  } catch {
    return null;
  }
};

type NarrateResult = {ok: boolean; fresh: boolean; text: string};

const narrate = async (dir: string, plain: boolean, signal?: AbortSignal): Promise<NarrateResult> => {
  const script = path.join(dir, 'script.md');
  if (!exists(script)) {
    return {ok: false, fresh: false, text: 'script.md does not exist yet: write the narration script first.'};
  }
  const digest = sha1(`${plain ? 'plain' : 'anchors'}|${readText(script)}`);
  const stamp = path.join(dir, 'logs', 'narration.sha1');
  if (readText(stamp).trim() === digest && loadNarration(dir)) {
    return {ok: true, fresh: false, text: ''};
  }
  const args = ['-m', 'core.tts', '--script', script, '--out', path.join(dir, 'public')];
  const lang = caseLang(dir);
  if (lang) {
    args.push('--lang', lang);
  }
  if (plain) {
    args.push('--plain');
  }
  const r = await run(PY, args, dir, 300000, signal);
  const res = lastJson(r.stdout);
  if (!res || !res.ok) {
    const errors: string[] = res?.errors ?? [clip(r.stderr || r.stdout, 12)];
    const head = plain ? 'SPEECH SYNTHESIS FAILED:' : 'SCRIPT REJECTED before speech synthesis:';
    return {ok: false, fresh: false, text: `${head}\n${errors.map((e) => `- ${e}`).join('\n')}`};
  }
  fs.mkdirSync(path.dirname(stamp), {recursive: true});
  fs.writeFileSync(stamp, digest);
  return {ok: true, fresh: true, text: ''};
};

const anchorTable = (n: any): string =>
  (n?.sentences ?? [])
    .map((s: any) => `${s.id} (${(s.end - s.start).toFixed(1)}s): ${String(s.text).slice(0, 70)}`)
    .join('\n');

const isPlaceholder = (dir: string, c: Carrier): boolean => {
  const src = readText(path.join(dir, c.source));
  return !src || (src.length < 600 && src.includes(c.placeholderMarker));
};

const lintAnchors = (dir: string, c: Carrier, n: any): string | null => {
  const known = new Set<string>([...(n?.sentences ?? []).map((s: any) => s.id), ...Object.keys(n?.anchors ?? {})]);
  const unknown = c.usedAnchors(dir).filter((u) => u !== 'end' && !known.has(u));
  if (!unknown.length) {
    return null;
  }
  const ids = (n?.sentences ?? []).map((s: any) => s.id);
  const hl = Object.keys(n?.anchors ?? {}).filter((a) => a.startsWith('hl:'));
  return `UNKNOWN ANCHORS in ${c.source}: ${unknown.join(', ')}. The script defines ${ids[0]}..${ids[ids.length - 1]}` +
    `${hl.map((a) => `, ${a}`).join('')}.`;
};

const imageBlock = (file: string) => ({type: 'image' as const, data: fs.readFileSync(file).toString('base64'), mimeType: 'image/jpeg'});
const textResult = (text: string, details: Record<string, unknown> = {}) => ({content: [{type: 'text' as const, text}], details});

const checkTool = async (dir: string, signal?: AbortSignal) => {
  const c = carrier(dir);
  const st = loadState(dir);
  st.checks += 1;
  saveState(dir, st);
  const t0 = Date.now();
  const stage = (name: string, extra: Record<string, unknown> = {}) =>
    logEvent(dir, 'tools.jsonl', {tool: 'c2v_check', check: st.checks, stage: name, sec: (Date.now() - t0) / 1000, ...extra});

  const nar = await narrate(dir, false, signal);
  if (!nar.ok) {
    stage('script_rejected');
    return textResult(nar.text, {stage: 'script'});
  }
  const n = loadNarration(dir);
  if (isPlaceholder(dir, c)) {
    stage('narrated');
    return textResult(
      `Narration bound: ${n.sentences.length} sentences, ${n.duration.toFixed(1)}s of speech. Anchor table:\n${anchorTable(n)}\n` +
        `Now write ${c.source} scheduled on these anchors and call c2v_check again.`,
      {stage: 'narrated'},
    );
  }
  const tsc = await c.typecheck(dir, run, signal);
  if (tsc) {
    stage('typecheck_failed');
    return textResult(tsc, {stage: 'typecheck'});
  }
  const lint = lintAnchors(dir, c, n);
  if (lint) {
    stage('anchor_lint');
    return textResult(lint, {stage: 'anchors'});
  }
  const probe = await c.probe(dir, PROBE_HZ, run, signal);
  if (!probe.ok) {
    stage('probe_failed');
    return textResult(`RUNTIME ERROR while probing the layout:\n${probe.error}`, {stage: 'probe'});
  }
  const report = await run(PY, ['-m', 'core.probe_report', path.join(dir, 'logs', 'probe.json'), '--visual', '--json', path.join(dir, 'logs', `check_${st.checks}.json`)], dir, 120000, signal);
  const hist = path.join(dir, 'logs', 'history');
  fs.mkdirSync(hist, {recursive: true});
  fs.copyFileSync(path.join(dir, c.source), path.join(hist, `check_${st.checks}_${path.basename(c.source)}`));
  fs.copyFileSync(path.join(dir, 'script.md'), path.join(hist, `check_${st.checks}_script.md`));
  const residual = report.stdout.trim() || clip(report.stderr, 12);
  if (report.code !== 0) {
    stage('defects', {code: report.code});
    return textResult(`${residual}\nFix every listed defect in one batch of edits, then call c2v_check again.`, {stage: 'defects'});
  }

  let advice = '';
  if (!st.timingAdvised) {
    st.timingAdvised = true;
    saveState(dir, st);
    try {
      const summary = JSON.parse(readText(path.join(dir, 'logs', `check_${st.checks}.json`)));
      const idle: string[] = summary.idle_sentences ?? [];
      if (idle.length) {
        advice = `\nAdvisory (shown once): nothing on screen changes while ${idle.join(', ')} ${idle.length > 1 ? 'are' : 'is'} spoken.`;
      }
    } catch {
      // advisory only
    }
  }

  const rr = await c.render(dir, true, run, signal);
  if (!rr.ok) {
    stage('render_failed');
    return textResult(`RENDER FAILED:\n${rr.error}`, {stage: 'render'});
  }
  st.renders += 1;
  const video = path.join(dir, 'out', 'video.mp4');
  if (!st.sheetShown) {
    const sheet = path.join(dir, 'out', 'contact_sheet.jpg');
    const sh = await run(PY, ['-m', 'core.probe_report', '--sheet', video, '--out', sheet, '--narration', narrationPath(dir)], dir, 300000, signal);
    st.sheetShown = true;
    saveState(dir, st);
    stage('rendered', {sheet: sh.code === 0});
    const text =
      `${residual}${advice}\nRENDERED out/video.mp4 (${(rr.seconds ?? 0).toFixed(1)}s). ` +
      'The 3×3 contact sheet below samples the whole video. If it shows a global problem (empty or unbalanced frames, clashing colors, ' +
      'content that does not match the narration), make at most ONE revision and call c2v_check again; otherwise reply DONE.';
    if (sh.code === 0 && exists(sheet)) {
      return {content: [{type: 'text' as const, text}, imageBlock(sheet)], details: {stage: 'rendered', video}};
    }
    return textResult(text, {stage: 'rendered', video});
  }
  saveState(dir, st);
  stage('rendered_final');
  return textResult(`${residual}${advice}\nRENDERED out/video.mp4 (${(rr.seconds ?? 0).toFixed(1)}s). This is the final video; reply DONE.`, {stage: 'final', video});
};

const narrateTool = async (dir: string, signal?: AbortSignal) => {
  const nar = await narrate(dir, true, signal);
  if (!nar.ok) {
    return textResult(nar.text, {stage: 'narrate'});
  }
  const n = loadNarration(dir);
  logEvent(dir, 'tools.jsonl', {tool: 'c2v_narrate', fresh: nar.fresh});
  return textResult(
    `Voiceover ready: public/narration.mp3, ${n.duration.toFixed(2)}s, ${n.sentences.length} sentences, ${(n.words ?? []).length} words. ` +
      'Word-level timestamps (seconds) are in public/narration.json (sentences[] and words[]). The video runs at 30 fps.',
    {stage: 'narrated'},
  );
};

const renderTool = async (dir: string, times: number[] | undefined, signal?: AbortSignal) => {
  const c = carrier(dir);
  if (!loadNarration(dir)) {
    return textResult('No voiceover yet: call c2v_narrate first.', {stage: 'render'});
  }
  const tsc = await c.typecheck(dir, run, signal);
  if (tsc) {
    return textResult(tsc, {stage: 'typecheck'});
  }
  const rr = await c.render(dir, false, run, signal);
  if (!rr.ok) {
    return textResult(`RENDER FAILED:\n${rr.error}`, {stage: 'render'});
  }
  const st = loadState(dir);
  st.renders += 1;
  saveState(dir, st);
  const seconds = rr.seconds ?? 0;
  const video = path.join(dir, 'out', 'video.mp4');
  const sheet = path.join(dir, 'out', `frames_${st.renders}.jpg`);
  const picks = (times && times.length ? times : [0.1, 0.25, 0.4, 0.55, 0.7, 0.9].map((p) => p * seconds)).slice(0, 9);
  const cols = Math.min(3, picks.length);
  const rows = Math.ceil(picks.length / cols);
  const sh = await run(PY, ['-m', 'core.probe_report', '--sheet', video, '--out', sheet, '--narration', narrationPath(dir),
    '--cols', String(cols), '--rows', String(rows), '--times', picks.map((t) => t.toFixed(2)).join(',')], dir, 300000, signal);
  logEvent(dir, 'tools.jsonl', {tool: 'c2v_render_direct', render: st.renders, seconds});
  const text = `Rendered out/video.mp4 (${seconds.toFixed(1)}s, ${rr.frames} frames). Frames at ${picks.map((t) => `${t.toFixed(1)}s`).join(', ')} attached.`;
  if (sh.code === 0 && exists(sheet)) {
    return {content: [{type: 'text' as const, text}, imageBlock(sheet)], details: {stage: 'rendered', video}};
  }
  return textResult(`${text}\n(frame extraction failed: ${clip(sh.stderr, 4)})`, {stage: 'rendered', video});
};

const outsideCase = (cmd: string, dir: string): boolean => {
  const tokens: string[] = cmd.match(/(?:^|\s)(~|\/|\.\.)[^\s;&|]*/g) ?? [];
  return tokens.some((tok) => {
    const t = tok.trim().replace(/^~/, process.env.HOME || '/root');
    const rel = path.relative(dir, path.resolve(dir, t));
    return rel.startsWith('..') || path.isAbsolute(rel);
  });
};

export default function ecovid(pi: ExtensionAPI) {
  pi.on('session_start', async (_event, ctx) => {
    try {
      carrier(ctx.cwd).syncRuntime(ctx.cwd);
    } catch (err) {
      logEvent(ctx.cwd, 'tools.jsonl', {tool: 'sync_runtime', error: String(err)});
    }
  });

  pi.on('context', async (event, ctx) => {
    if (CONTEXT !== 'compact') {
      return undefined;
    }
    const stats: CompactStats = {turns: 0, boundary: 0, prunedBlocks: 0};
    const messages = compactContext(event.messages, {mode: 'compact', stride: STRIDE, window: WINDOW}, stats);
    logEvent(ctx.cwd, 'compact.jsonl', {...stats, stride: STRIDE, window: WINDOW});
    return {messages};
  });

  pi.on('tool_call', async (event, ctx) => {
    const dir = ctx.cwd;
    const input = (event.input ?? {}) as Record<string, any>;
    if (event.toolName === 'write' || event.toolName === 'edit' || event.toolName === 'read') {
      const target = path.resolve(dir, String(input.path ?? input.file_path ?? ''));
      const rel = path.relative(dir, target);
      if (target.startsWith(ECOVID + path.sep)) {
        return {block: true, reason: 'Harness internals are not part of the task; work inside the case directory.'};
      }
      if (MODE === 'llm_timing' && carrier(dir).baselineHidden.some((h) => rel === h || rel.startsWith(`${h}/`))) {
        return {block: true, reason: `${rel} belongs to the harness; write ${carrier(dir).source} yourself.`};
      }
      if (event.toolName === 'read') {
        return undefined;
      }
      if (rel.startsWith('..') || path.isAbsolute(rel)) {
        return {block: true, reason: `Only files inside the case directory may be written (${target}).`};
      }
      const c = carrier(dir);
      const hit = [...PROTECTED, ...c.protectedPaths].find((p) => rel === p.replace(/\/$/, '') || rel.startsWith(p));
      if (hit) {
        return {block: true, reason: `${rel} is managed by the harness. Edit script.md and ${c.source} (your own helper files are fine).`};
      }
      return undefined;
    }
    if (event.toolName === 'bash') {
      const cmd = String(input.command ?? '');
      if (RENDER_CMD.test(cmd)) {
        return {
          block: true,
          reason: MODE === 'bind'
            ? 'The harness renders the final video itself once c2v_check is clean; call c2v_check.'
            : 'Render with the c2v_render_direct tool.',
        };
      }
      if (cmd.includes(ECOVID) || /ecovid\/(extension|core|remotion|prompts)/.test(cmd)) {
        return {block: true, reason: 'Harness internals are not part of the task; work inside the case directory.'};
      }
      if (MODE === 'llm_timing' && carrier(dir).baselineHidden.some((h) => cmd.includes(h) || cmd.includes(path.basename(h)))) {
        return {block: true, reason: `${carrier(dir).baselineHidden.join(', ')} belong to the harness; write ${carrier(dir).source} yourself.`};
      }
      if (RECURSIVE.test(cmd) && outsideCase(cmd, dir)) {
        return {block: true, reason: 'Recursive scans outside the case directory are not allowed (shared storage).'};
      }
    }
    return undefined;
  });

  if (MODE === 'llm_timing') {
    pi.registerTool({
      name: 'c2v_narrate',
      label: 'Narrate',
      description: 'Synthesize the voiceover from script.md (plain sentences). Writes public/narration.mp3 and word-level timestamps in public/narration.json.',
      parameters: Type.Object({}),
      executionMode: 'sequential',
      async execute(_id, _params, signal, _onUpdate, ctx) {
        return narrateTool(ctx.cwd, signal);
      },
    });
    pi.registerTool({
      name: 'c2v_render_direct',
      label: 'Render',
      description:
        'Type-check and render the video to out/video.mp4, then return frames from the rendered video for visual inspection. ' +
        'Optionally pass times (seconds) to choose which frames are returned (max 9).',
      parameters: Type.Object({
        times: Type.Optional(Type.Array(Type.Number(), {description: 'Timestamps in seconds to sample (max 9).'})),
      }),
      executionMode: 'sequential',
      async execute(_id, params, signal, _onUpdate, ctx) {
        return renderTool(ctx.cwd, (params as {times?: number[]}).times, signal);
      },
    });
  } else {
    pi.registerTool({
      name: 'c2v_check',
      label: 'Check',
      description:
        'Scene-layout verifier. Synthesizes speech when script.md changed (rejecting scripts without sentence anchors), binds anchors, ' +
        'type-checks the video source, probes the scene layout at 8 Hz and reports overlaps, occlusions, overflows, low contrast and small text. ' +
        'When clean it renders out/video.mp4 and returns a contact sheet once.',
      parameters: Type.Object({}),
      executionMode: 'sequential',
      async execute(_id, _params, signal, _onUpdate, ctx) {
        return checkTool(ctx.cwd, signal);
      },
    });
  }
}
