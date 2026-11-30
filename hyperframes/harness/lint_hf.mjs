#!/usr/bin/env node
// Static checks of index.html before probing: managed elements and script syntax.
//
// usage: node lint_hf.mjs <caseDir>   -> {"ok": bool, "errors": [...]}
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import {managedErrors, parseArgs, syncAssets} from './common.mjs';

const args = parseArgs(process.argv.slice(2), {});
const dir = path.resolve(args._[0] || '.');
syncAssets(dir);
const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
const errors = managedErrors(html);

const scripts = [...html.matchAll(/<script(?![^>]*\bsrc=)([^>]*)>([\s\S]*?)<\/script>/g)];
for (const m of scripts) {
  const code = m[2];
  const line = html.slice(0, m.index).split('\n').length;
  try {
    new vm.Script(code, {filename: 'index.html', lineOffset: line - 1});
  } catch (err) {
    const where = String(err.stack || '').match(/index\.html:(\d+)/);
    errors.push(`script syntax error${where ? ` at index.html:${where[1]}` : ` in the <script> starting at line ${line}`}: ${err.message}`);
  }
}
for (const m of html.matchAll(/<(?:script|link|img|audio|video|source)\b[^>]*\b(?:src|href)=["']([^"']+)["']/g)) {
  const ref = m[1];
  if (/^(https?:|data:)/.test(ref) || ref.startsWith('assets/narration.wav')) {
    continue;
  }
  if (!fs.existsSync(path.join(dir, ref))) {
    errors.push(`missing local asset: ${ref}`);
  }
}
process.stdout.write(JSON.stringify({ok: errors.length === 0, errors}) + '\n');
