// Shared helpers for the HyperFrames carrier: managed elements, assets, browser.
import fs from 'node:fs';
import path from 'node:path';

export const HF = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
export const ROOT = path.resolve(HF, '..');
export const ECOVID = path.join(ROOT, 'ecovid');
export const WIDTH = 1920;
export const HEIGHT = 1080;
export const FPS = 30;

export const parseArgs = (argv, spec) => {
  const out = {_: [], ...spec};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith('--')) {
      out._.push(a);
      continue;
    }
    const key = a.slice(2).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
    out[key] = typeof spec[key] === 'boolean' ? true : argv[++i];
  }
  return out;
};

export const browserExecutable = () => {
  const candidates = [process.env.HYPERFRAMES_BROWSER_PATH, process.env.REMOTION_BROWSER_EXECUTABLE, path.join(ECOVID, 'remotion', 'chromium.sh')];
  return candidates.find((p) => p && fs.existsSync(p));
};

export const readNarration = (dir) => {
  try {
    return JSON.parse(fs.readFileSync(path.join(dir, 'public', 'narration.json'), 'utf8'));
  } catch {
    return null;
  }
};

// Harness-owned assets: GSAP, KaTeX and the synthesized narration.
export const syncAssets = (dir) => {
  const assets = path.join(dir, 'assets');
  fs.mkdirSync(assets, {recursive: true});
  const nm = path.join(HF, 'node_modules');
  fs.copyFileSync(path.join(nm, 'gsap', 'dist', 'gsap.min.js'), path.join(assets, 'gsap.min.js'));
  const katex = path.join(nm, 'katex', 'dist');
  fs.mkdirSync(path.join(assets, 'katex'), {recursive: true});
  for (const f of ['katex.min.js', 'katex.min.css']) {
    fs.copyFileSync(path.join(katex, f), path.join(assets, 'katex', f));
  }
  fs.cpSync(path.join(katex, 'fonts'), path.join(assets, 'katex', 'fonts'), {recursive: true});
  const wav = path.join(dir, 'public', 'narration.wav');
  if (fs.existsSync(wav)) {
    fs.copyFileSync(wav, path.join(assets, 'narration.wav'));
  }
};

const MANAGED = {
  anchors: /<script\s+id=["']anchors["'][^>]*>[\s\S]*?<\/script>/,
  root: /<div\b[^>]*\bid=["']root["'][^>]*>/,
  audio: /<audio\b[^>]*\bid=["']narration["'][^>]*>/,
};

export const managedErrors = (html) => {
  const errors = [];
  if (!MANAGED.anchors.test(html)) {
    errors.push('missing <script id="anchors">window.A = {};</script> (keep it; the harness fills it)');
  }
  const root = html.match(MANAGED.root)?.[0];
  if (!root) {
    errors.push('missing <div id="root" data-composition-id="main" data-width="1920" data-height="1080" data-duration="0">');
  } else if (!/data-composition-id=["']main["']/.test(root)) {
    errors.push('#root must keep data-composition-id="main"');
  }
  if (!MANAGED.audio.test(html)) {
    errors.push('missing <audio id="narration" src="assets/narration.wav"> inside #root');
  }
  if (!/__timelines\s*\[\s*["']main["']\s*\]\s*=/.test(html)) {
    errors.push('register the paused GSAP timeline as window.__timelines["main"] = tl');
  }
  return errors;
};

const setAttr = (tag, name, value) =>
  new RegExp(`\\b${name}=["'][^"']*["']`).test(tag) ? tag.replace(new RegExp(`\\b${name}=["'][^"']*["']`), `${name}="${value}"`) : tag.replace(/>$/, ` ${name}="${value}">`);

// Fill window.A from the measured narration and size the composition to it.
export const injectManaged = (dir, {anchors = true} = {}) => {
  const file = path.join(dir, 'index.html');
  let html = fs.readFileSync(file, 'utf8');
  const n = readNarration(dir);
  if (!n) {
    return {html, duration: 0};
  }
  const rootTag = html.match(MANAGED.root)?.[0];
  const authored = rootTag ? parseFloat(rootTag.match(/data-duration=["']([\d.]+)["']/)?.[1] ?? '0') : 0;
  const duration = anchors || !(authored > 0) ? Math.round((n.duration + 1) * 1000) / 1000 : authored;
  if (anchors) {
    const table = {...n.anchors, end: n.duration};
    html = html.replace(MANAGED.anchors, `<script id="anchors">window.A = ${JSON.stringify(table)};</script>`);
  }
  if (rootTag) {
    html = html.replace(rootTag, setAttr(rootTag, 'data-duration', duration));
  }
  const audioTag = html.match(MANAGED.audio)?.[0];
  if (audioTag) {
    html = html.replace(audioTag, setAttr(setAttr(audioTag, 'data-start', 0), 'data-duration', n.duration));
  }
  fs.writeFileSync(file, html);
  return {html, duration};
};

export const errorText = (err) =>
  String(err?.stack || err?.message || err)
    .split('\n')
    .filter((l) => !/node_modules|node:internal/.test(l))
    .slice(0, 12)
    .join('\n');
