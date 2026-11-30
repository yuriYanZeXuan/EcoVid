#!/usr/bin/env node
// Render a case to MP4.
//
// usage: node render_direct.mjs <caseDir> [--out out/video.mp4] [--narration]
//                                          [--concurrency N] [--crf 20]
import fs from 'node:fs';
import path from 'node:path';
import {renderMedia, selectComposition} from '@remotion/renderer';
import {browserExecutable, bundleCase, chromiumOptions, errorText, parseArgs, readNarration, usesTimeline} from './common.mjs';

const args = parseArgs(process.argv.slice(2), {
  out: '',
  narration: false,
  concurrency: '',
  crf: '20',
  composition: 'Direct',
});

const caseDir = path.resolve(args._[0] || '.');
const outPath = path.resolve(caseDir, args.out || path.join('out', 'video.mp4'));

const main = async () => {
  const started = Date.now();
  const serveUrl = await bundleCase(caseDir);
  const inputProps = {narration: readNarration(caseDir), useNarrationDuration: args.narration || usesTimeline(caseDir)};
  const composition = await selectComposition({
    serveUrl,
    id: args.composition,
    inputProps,
    browserExecutable: browserExecutable(),
    chromiumOptions,
    logLevel: 'error',
    timeoutInMilliseconds: 60000,
  });
  fs.mkdirSync(path.dirname(outPath), {recursive: true});
  const tmp = outPath.replace(/\.mp4$/, '.partial.mp4');
  await renderMedia({
    composition,
    serveUrl,
    inputProps,
    codec: 'h264',
    audioCodec: 'aac',
    crf: Number(args.crf),
    outputLocation: tmp,
    overwrite: true,
    concurrency: args.concurrency ? Number(args.concurrency) : null,
    browserExecutable: browserExecutable(),
    chromiumOptions,
    timeoutInMilliseconds: 120000,
    logLevel: 'error',
  });
  fs.renameSync(tmp, outPath);
  const result = {
    ok: true,
    out: outPath,
    fps: composition.fps,
    durationInFrames: composition.durationInFrames,
    seconds: composition.durationInFrames / composition.fps,
    elapsed: (Date.now() - started) / 1000,
  };
  process.stdout.write(JSON.stringify(result) + '\n');
};

main().catch((err) => {
  process.stdout.write(JSON.stringify({ok: false, error: errorText(err)}) + '\n');
  process.exit(2);
});
