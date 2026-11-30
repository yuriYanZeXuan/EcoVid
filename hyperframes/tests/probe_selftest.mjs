#!/usr/bin/env node
// HyperFrames carrier self-test without an LLM or TTS: a fixture narration and a
// composition with one planted overlap and one planted overflow must produce
// exactly those two residuals, and the managed elements must be filled in.
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const HF = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const ROOT = path.resolve(HF, '..');
const PY = process.env.ECOVID_PYTHON || 'python3';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'hf-selftest-'));
fs.cpSync(path.join(HF, 'template'), dir, {recursive: true});
fs.mkdirSync(path.join(dir, 'public'), {recursive: true});
fs.writeFileSync(path.join(dir, 'public', 'narration.json'), JSON.stringify({
  version: 1,
  audio: 'narration.mp3',
  duration: 6,
  lang: 'en',
  anchors: {s1: 0.1, s2: 2.1, s3: 4.1, 'hl:key': 3.0, end: 6},
  sentences: [
    {id: 's1', text: 'First.', start: 0.1, end: 1.9},
    {id: 's2', text: 'Second.', start: 2.1, end: 3.9},
    {id: 's3', text: 'Third.', start: 4.1, end: 5.9},
  ],
}));
let html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
html = html.replace('<!-- Placeholder: the agent replaces this composition. -->', `
    <div id="a" style="position:absolute;left:100px;top:100px;width:600px;height:80px;font-size:48px;opacity:0">Title text here</div>
    <div id="b" style="position:absolute;left:120px;top:140px;width:600px;height:80px;font-size:48px;opacity:0">Overlapping line</div>
    <div id="c" style="position:absolute;left:1700px;top:600px;width:400px;height:80px;font-size:48px;opacity:0">Runs off the edge</div>`);
html = html.replace('window.__timelines["main"] = tl;', `tl.to('#a', {opacity: 1, duration: 0.3}, A.s1);
    tl.to('#b', {opacity: 1, duration: 0.3}, A.s2);
    tl.to('#c', {opacity: 1, duration: 0.3}, A["hl:key"]);
    window.__timelines["main"] = tl;`);
fs.writeFileSync(path.join(dir, 'index.html'), html);

const lint = JSON.parse(execFileSync(process.execPath, [path.join(HF, 'harness', 'lint_hf.mjs'), dir], {encoding: 'utf8'}).trim());
assert.ok(lint.ok, `lint: ${lint.errors}`);
const probe = JSON.parse(execFileSync(process.execPath, [path.join(HF, 'harness', 'check_hf.mjs'), dir, '--hz', '8'], {encoding: 'utf8'}).trim().split('\n').pop());
assert.ok(probe.ok, JSON.stringify(probe));
const filled = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
assert.ok(filled.includes('"hl:key":3'), 'window.A is filled from the narration');
assert.ok(/id="root"[^>]*data-duration="7"/.test(filled), 'root duration = narration + 1 s');

let report = '';
try {
  execFileSync(PY, ['-m', 'core.probe_report', path.join(dir, 'logs', 'probe.json'), '--visual'], {
    encoding: 'utf8',
    env: {...process.env, PYTHONPATH: path.join(ROOT, 'ecovid')},
  });
} catch (err) {
  report = String(err.stdout);
}
assert.match(report, /2 defects/);
assert.match(report, /OVERLAP .*s2/);
assert.match(report, /OVERFLOW .*right edge/);
fs.rmSync(dir, {recursive: true, force: true});
console.log('hyperframes probe self-test ok');
