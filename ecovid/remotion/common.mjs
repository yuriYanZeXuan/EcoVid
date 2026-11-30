import fs from 'node:fs';
import path from 'node:path';
import {bundle} from '@remotion/bundler';

export const HERE = path.dirname(new URL(import.meta.url).pathname);

export const parseArgs = (argv, spec) => {
  const out = {_: []};
  for (const [k, v] of Object.entries(spec)) {
    out[k] = v;
  }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith('--')) {
      out._.push(a);
      continue;
    }
    const key = a.slice(2).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
    if (typeof spec[key] === 'boolean') {
      out[key] = true;
    } else {
      out[key] = argv[++i];
    }
  }
  return out;
};

export const browserExecutable = () => {
  const env = process.env.REMOTION_BROWSER_EXECUTABLE;
  return env && fs.existsSync(env) ? env : null;
};

export const chromiumOptions = {
  gl: 'swangle',
  enableMultiProcessOnLinux: true,
};

// Uses the Direct.tsx anchors runtime when the authored file imports it.
export const usesTimeline = (caseDir) => {
  try {
    const src = fs.readFileSync(path.join(caseDir, 'src', 'Direct.tsx'), 'utf8');
    return /from\s+['"]\.\/runtime\/timeline['"]/.test(src);
  } catch {
    return false;
  }
};

export const bundleCase = async (caseDir) => {
  const outDir = path.join(caseDir, '.cache', 'bundle');
  fs.rmSync(outDir, {recursive: true, force: true});
  return bundle({
    entryPoint: path.join(caseDir, 'src', 'index.ts'),
    outDir,
    publicDir: path.join(caseDir, 'public'),
    enableCaching: true,
    onProgress: () => undefined,
  });
};

export const readNarration = (caseDir) => {
  try {
    return JSON.parse(fs.readFileSync(path.join(caseDir, 'public', 'narration.json'), 'utf8'));
  } catch {
    return null;
  }
};

export const errorText = (err) => {
  const msg = String(err?.stack || err?.message || err);
  return msg
    .split('\n')
    .filter((l) => !/node_modules|node:internal|webpack-internal|at async/.test(l))
    .slice(0, 12)
    .join('\n');
};
