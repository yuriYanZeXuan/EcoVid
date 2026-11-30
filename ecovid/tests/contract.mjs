#!/usr/bin/env node
// Cross-file contracts: the prompts only promise tools, runtime exports and
// files that the extension and the template actually provide.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const ECOVID = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const read = (p) => fs.readFileSync(path.join(ECOVID, p), 'utf8');

const bind = read('prompts/bind.md');
const timing = read('prompts/llm_timing.md');
const ext = read('extension/index.ts') + read('extension/carriers.ts');
const timeline = read('template/src/runtime/timeline.tsx');
const core = read('template/src/runtime/core.tsx');
const root = read('template/src/Root.tsx');
const models = JSON.parse(read('agent-home/models.json'));

const exportsOf = (src) => new Set([...src.matchAll(/export const (\w+)/g)].map((m) => m[1]));
const tl = exportsOf(timeline);
const co = exportsOf(core);

for (const name of ['Beat', 'NarrationAudio', 'useAt']) {
  assert.ok(tl.has(name), `runtime/timeline exports ${name}`);
  assert.ok(bind.includes(name), `bind.md documents ${name}`);
}
for (const name of ['Tex', 'El', 'Canvas', 'ease', 'clamp01']) {
  assert.ok(co.has(name), `runtime/core exports ${name}`);
  assert.ok(bind.includes(name), `bind.md documents ${name}`);
}

assert.ok(/name: 'c2v_check'/.test(ext), 'bind mode registers c2v_check');
assert.ok(/name: 'c2v_narrate'/.test(ext) && /name: 'c2v_render_direct'/.test(ext), 'llm_timing mode registers its tools');
assert.ok(bind.includes('c2v_check') && !bind.includes('c2v_render_direct'), 'bind prompt names only its own tool');
assert.ok(timing.includes('c2v_narrate') && timing.includes('c2v_render_direct') && !timing.includes('c2v_check'), 'baseline prompt names only its tools');
assert.ok(!timing.includes('[[s'), 'baseline prompt has no symbolic anchors');

assert.ok(root.includes('id="Direct"') && root.includes('id="DirectProbe"'), 'Root registers Direct and DirectProbe');
assert.ok(root.includes('directDurationSeconds'), 'Root honours authored durations for the baseline');
assert.ok(/WIDTH = 1280/.test(root) && /HEIGHT = 720/.test(root) && /FPS = 30/.test(root), 'Remotion canvas is 1280x720 @ 30 fps');

for (const p of ['src/runtime/', 'src/Root.tsx', 'src/index.ts', 'public/', 'out/']) {
  assert.ok(ext.includes(`'${p}'`), `extension protects ${p}`);
}
for (const f of ['template/src/index.ts', 'template/src/Direct.tsx', 'template/case.json', 'remotion/check_direct.mjs', 'remotion/render_direct.mjs', 'remotion/chromium.sh']) {
  assert.ok(fs.existsSync(path.join(ECOVID, f)), `${f} exists`);
}
const probe = read('template/src/runtime/DirectProbe.tsx');
assert.ok(probe.includes("PROBE_PREFIX = '__ECOVID_PROBE__'") && read('remotion/check_direct.mjs').includes("'__ECOVID_PROBE__'"), 'probe prefix matches');

for (const [id, prov] of Object.entries(models.providers)) {
  const key = String(prov.apiKey ?? '');
  assert.ok(key === 'EMPTY' || key.startsWith('$'), `provider ${id} reads its key from the environment`);
}

const hfPrompt = path.join(ECOVID, '..', 'hyperframes', 'prompts', 'bind.md');
if (fs.existsSync(hfPrompt)) {
  const hf = fs.readFileSync(hfPrompt, 'utf8');
  for (const managed of ['<script id="anchors">window.A = {};</script>', 'data-composition-id="main"', '<audio id="narration" src="assets/narration.wav">', 'window.__timelines["main"]', 'c2v_check']) {
    assert.ok(hf.includes(managed), `hyperframes bind prompt mentions ${managed}`);
  }
  assert.ok(ext.includes("registerCarrier('hyperframes'"), 'extension registers the hyperframes carrier');
}

const mnPrompt = path.join(ECOVID, '..', 'manim', 'prompts', 'bind.md');
if (fs.existsSync(mnPrompt)) {
  const mn = fs.readFileSync(mnPrompt, 'utf8');
  const rt = fs.readFileSync(path.join(ECOVID, '..', 'manim', 'runtime_manim.py'), 'utf8');
  for (const name of ['A', 'at', 'NarratedScene']) {
    assert.ok(new RegExp(`(^|\\n)(def |class )?${name}\\b`).test(rt), `runtime_manim defines ${name}`);
  }
  assert.ok(mn.includes('from runtime_manim import A, at, NarratedScene') && mn.includes('class Direct(NarratedScene)'), 'manim prompt documents the runtime');
  assert.ok(ext.includes("registerCarrier('manim'"), 'extension registers the manim carrier');
}

console.log('contracts ok');
