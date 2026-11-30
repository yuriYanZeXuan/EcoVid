#!/usr/bin/env node
// Probe the structured scene layout of a HyperFrames composition without
// rendering video: seek the paused GSAP timeline at --hz and run the shared
// layout collector (ecovid/template/src/runtime/collect.ts) on #root.
//
// usage: node check_hf.mjs <caseDir> [--hz 8] [--out logs/probe.json] [--manual]
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {transform} from 'esbuild';
import puppeteer from 'puppeteer-core';
import {FPS, HEIGHT, ECOVID, WIDTH, browserExecutable, errorText, injectManaged, parseArgs, readNarration, syncAssets} from './common.mjs';

const args = parseArgs(process.argv.slice(2), {hz: '8', out: '', manual: false});
const dir = path.resolve(args._[0] || '.');
const outPath = path.resolve(dir, args.out || path.join('logs', 'probe.json'));
const hz = Math.max(0.1, parseFloat(args.hz));

const fail = (stage, err) => {
  const payload = {ok: false, stage, error: typeof err === 'string' ? err : errorText(err)};
  fs.mkdirSync(path.dirname(outPath), {recursive: true});
  fs.writeFileSync(outPath, JSON.stringify(payload, null, 1));
  process.stdout.write(JSON.stringify(payload) + '\n');
  process.exit(2);
};

const collector = async () => {
  const src = fs.readFileSync(path.join(ECOVID, 'template', 'src', 'runtime', 'collect.ts'), 'utf8');
  const {code} = await transform(src, {loader: 'ts', format: 'iife', globalName: '__ecovidCollectModule'});
  return `${code}\nwindow.__ecovidCollect = __ecovidCollectModule.collectLayout;`;
};

const main = async () => {
  const started = Date.now();
  syncAssets(dir);
  const {duration: injected} = injectManaged(dir, {anchors: !args.manual});
  const script = await collector();
  const browser = await puppeteer.launch({
    executablePath: browserExecutable(),
    headless: 'shell',
    args: ['--no-sandbox', '--allow-file-access-from-files', '--disable-dev-shm-usage', '--autoplay-policy=no-user-gesture-required'],
    defaultViewport: {width: WIDTH, height: HEIGHT},
  });
  const pageErrors = [];
  try {
    const page = await browser.newPage();
    page.on('pageerror', (err) => pageErrors.length < 20 && pageErrors.push(String(err.message || err).slice(0, 300)));
    page.on('console', (msg) => msg.type() === 'error' && pageErrors.length < 20 && pageErrors.push(msg.text().slice(0, 300)));
    await page.goto(pathToFileURL(path.join(dir, 'index.html')).href, {waitUntil: 'load', timeout: 60000});
    await page.evaluate(() => (document.fonts ? document.fonts.ready.then(() => true) : true));
    const info = await page.evaluate(() => {
      const tl = window.__timelines && window.__timelines.main;
      const root = document.getElementById('root');
      return {
        timeline: Boolean(tl),
        paused: tl ? tl.paused() : false,
        tlDuration: tl ? tl.duration() : 0,
        rootDuration: root ? parseFloat(root.dataset.duration || '0') : 0,
        root: Boolean(root),
      };
    });
    if (!info.root) {
      fail('composition', 'index.html has no #root element');
    }
    if (!info.timeline) {
      fail('composition', `GSAP timeline not registered: create it with gsap.timeline({ paused: true }) and set window.__timelines["main"] = tl.${pageErrors.length ? ` Page errors: ${pageErrors.join(' | ')}` : ''}`);
    }
    const duration = info.rootDuration || injected || info.tlDuration;
    await page.addScriptTag({content: script});
    const frames = [];
    for (let k = 0; k / hz < duration; k++) {
      const t = Math.round((k / hz) * 1000) / 1000;
      const snap = await page.evaluate(
        (tt, W, H) => {
          const tl = window.__timelines.main;
          tl.seek(tt, false);
          for (const el of document.querySelectorAll('#root [data-start]')) {
            if (el.tagName === 'AUDIO' || el.tagName === 'VIDEO') {
              continue;
            }
            const s = parseFloat(el.dataset.start || '0');
            const d = el.dataset.duration ? parseFloat(el.dataset.duration) : Infinity;
            el.style.visibility = tt >= s && tt < s + d ? '' : 'hidden';
          }
          return window.__ecovidCollect(document.getElementById('root'), W, H);
        },
        t,
        WIDTH,
        HEIGHT,
      );
      frames.push({f: Math.round(t * FPS), t, W: WIDTH, H: HEIGHT, ...snap});
    }
    const narration = readNarration(dir);
    const payload = {
      ok: true,
      carrier: 'hyperframes',
      fps: FPS,
      width: WIDTH,
      height: HEIGHT,
      durationInFrames: Math.round(duration * FPS),
      seconds: duration,
      hz,
      min_font: 36,
      timeline: info,
      sampled: frames.length,
      received: frames.length,
      narration: narration ? {duration: narration.duration, sentences: narration.sentences} : null,
      pageErrors,
      elapsed: (Date.now() - started) / 1000,
      frames,
    };
    fs.mkdirSync(path.dirname(outPath), {recursive: true});
    fs.writeFileSync(outPath, JSON.stringify(payload));
    process.stdout.write(JSON.stringify({ok: true, out: outPath, sampled: frames.length, seconds: duration, elapsed: payload.elapsed, pageErrors: pageErrors.length}) + '\n');
  } finally {
    await browser.close();
  }
};

main().catch((err) => fail('probe', err));
