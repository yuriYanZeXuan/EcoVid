#!/usr/bin/env node
// Render a HyperFrames case to out/video.mp4 with the HyperFrames CLI.
//
// usage: node render_hf.mjs <caseDir> [--manual] [--quality looks] [--workers 4]
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {FPS, HF, browserExecutable, injectManaged, parseArgs, syncAssets} from './common.mjs';

const args = parseArgs(process.argv.slice(2), {manual: false, quality: 'looks', workers: '4'});
const dir = path.resolve(args._[0] || '.');
const out = path.join(dir, 'out', 'video.mp4');
const tmp = path.join(dir, 'out', 'video.partial.mp4');

const done = (payload, code = 0) => {
  process.stdout.write(JSON.stringify(payload) + '\n');
  process.exit(code);
};

syncAssets(dir);
injectManaged(dir, {anchors: !args.manual});
fs.mkdirSync(path.dirname(out), {recursive: true});
const started = Date.now();
const bin = path.join(HF, 'node_modules', 'hyperframes', 'bin', 'hyperframes.mjs');
const r = spawnSync(process.execPath, [bin, 'render', dir, '-o', tmp, '-q', args.quality, '-w', String(args.workers), '--quiet'], {
  cwd: dir,
  encoding: 'utf8',
  timeout: 1800000,
  env: {
    ...process.env,
    HYPERFRAMES_BROWSER_PATH: browserExecutable() || '',
    HYPERFRAMES_NO_TELEMETRY: '1',
    HYPERFRAMES_SKIP_SKILLS: '1',
    DO_NOT_TRACK: '1',
  },
});
if (r.status !== 0 || !fs.existsSync(tmp)) {
  done({ok: false, error: `${(r.stderr || '').trim().split('\n').slice(-12).join('\n')}\n${(r.stdout || '').trim().split('\n').slice(-6).join('\n')}`.trim()}, 2);
}
fs.renameSync(tmp, out);
const probe = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out], {encoding: 'utf8'});
const seconds = parseFloat(probe.stdout.trim() || '0');
done({ok: true, out, seconds, durationInFrames: Math.round(seconds * FPS), elapsed: (Date.now() - started) / 1000});
