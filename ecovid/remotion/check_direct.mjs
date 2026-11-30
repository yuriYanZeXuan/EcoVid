#!/usr/bin/env node
// Probe the structured scene layout of a case without rasterizing pixels.
//
// usage: node check_direct.mjs <caseDir> [--hz 8] [--out logs/probe.json] [--visual]
//                                         [--narration] [--concurrency N]
//
// Renders the DirectProbe composition with imageFormat "none" at the sampled
// frames; each frame logs element boxes, stacking and styling, written to
// --out as {fps, width, height, durationInFrames, hz, frames: [...]}.
import fs from 'node:fs';
import path from 'node:path';
import {renderFrames, selectComposition} from '@remotion/renderer';
import {browserExecutable, bundleCase, chromiumOptions, errorText, parseArgs, readNarration, usesTimeline} from './common.mjs';

const PREFIX = '__ECOVID_PROBE__';

const args = parseArgs(process.argv.slice(2), {
  hz: '8',
  out: '',
  visual: false,
  narration: false,
  concurrency: '',
  json: false,
});

const caseDir = path.resolve(args._[0] || '.');
const outPath = path.resolve(caseDir, args.out || path.join('logs', 'probe.json'));
const hz = Math.max(0.1, parseFloat(args.hz));

const fail = (stage, err) => {
  const payload = {ok: false, stage, error: errorText(err)};
  fs.mkdirSync(path.dirname(outPath), {recursive: true});
  fs.writeFileSync(outPath, JSON.stringify(payload, null, 1));
  process.stdout.write(JSON.stringify(payload) + '\n');
  process.exit(2);
};

const main = async () => {
  const started = Date.now();
  let serveUrl;
  try {
    serveUrl = await bundleCase(caseDir);
  } catch (err) {
    fail('bundle', err);
  }
  const inputProps = {narration: readNarration(caseDir), useNarrationDuration: args.narration || usesTimeline(caseDir)};
  let composition;
  try {
    composition = await selectComposition({
      serveUrl,
      id: 'DirectProbe',
      inputProps,
      browserExecutable: browserExecutable(),
      chromiumOptions,
      logLevel: 'error',
      timeoutInMilliseconds: 60000,
    });
  } catch (err) {
    fail('composition', err);
  }
  const {fps, durationInFrames, width, height} = composition;
  const step = fps / hz;
  const frames = [];
  for (let k = 0; ; k++) {
    const f = Math.round(k * step);
    if (f >= durationInFrames) {
      break;
    }
    if (frames[frames.length - 1] !== f) {
      frames.push(f);
    }
  }
  const byFrame = new Map();
  const pageErrors = [];
  try {
    await renderFrames({
      composition,
      serveUrl,
      inputProps,
      frames,
      imageFormat: 'none',
      outputDir: null,
      onStart: () => undefined,
      onFrameUpdate: () => undefined,
      onBrowserLog: (log) => {
        const text = String(log.text || '');
        const at = text.indexOf(PREFIX);
        if (at >= 0) {
          try {
            const rec = JSON.parse(text.slice(at + PREFIX.length));
            byFrame.set(rec.f, rec);
          } catch (err) {
            pageErrors.push(`unparsable probe line: ${String(err)}`);
          }
        } else if (log.type === 'error' && pageErrors.length < 20) {
          pageErrors.push(text.slice(0, 400));
        }
      },
      concurrency: args.concurrency ? Number(args.concurrency) : null,
      browserExecutable: browserExecutable(),
      chromiumOptions,
      timeoutInMilliseconds: 60000,
      logLevel: 'error',
    });
  } catch (err) {
    fail('probe', err);
  }
  // Console events can trail the last frame by a few milliseconds.
  for (let wait = 0; wait < 20 && byFrame.size < frames.length; wait++) {
    await new Promise((r) => setTimeout(r, 50));
  }
  const records = frames.map((f) => byFrame.get(f)).filter(Boolean);
  const narration = inputProps.narration;
  const payload = {
    ok: true,
    fps,
    width,
    height,
    durationInFrames,
    seconds: durationInFrames / fps,
    hz,
    visual: Boolean(args.visual),
    sampled: frames.length,
    received: records.length,
    narration: narration ? {duration: narration.duration, sentences: narration.sentences} : null,
    pageErrors,
    elapsed: (Date.now() - started) / 1000,
    frames: records,
  };
  fs.mkdirSync(path.dirname(outPath), {recursive: true});
  fs.writeFileSync(outPath, JSON.stringify(payload));
  const summary = {ok: true, out: outPath, sampled: frames.length, received: records.length, seconds: payload.seconds, elapsed: payload.elapsed};
  process.stdout.write(JSON.stringify(summary) + '\n');
};

main().catch((err) => fail('internal', err));
