#!/usr/bin/env node
// Epoch-compaction checks.
//
//   node compact_replay.mjs --self-test              synthetic trajectory invariants
//   node compact_replay.mjs <session.jsonl> [--stride 4 --window 2]
//        replays a recorded PiAgent session request by request and reports the
//        context size and the longest common prefix kept between requests.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {boundary, compactContext, splitTurns} from '../extension/compact.ts';

const args = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? Number(args[i + 1]) : dflt;
};

const lcp = (a, b) => {
  const n = Math.min(a.length, b.length);
  let i = 0;
  while (i < n && a.charCodeAt(i) === b.charCodeAt(i)) {
    i++;
  }
  return i;
};

// Turns cycle through a full rewrite, a partial edit and a check.
const turn = (k, file = 'src/Direct.tsx') => {
  const id = `call_${k}`;
  const kind = ['check', 'write', 'edit'][k % 3];
  const call = {
    write: {type: 'toolCall', id, name: 'write', arguments: {path: file, content: `// draft ${k}\n`.repeat(40)}},
    edit: {type: 'toolCall', id, name: 'edit', arguments: {path: file, edits: [{oldText: `draft ${k - 1}`, newText: `draft ${k}`}]}},
    check: {type: 'toolCall', id, name: 'c2v_check', arguments: {}},
  }[kind];
  const result = kind === 'check'
    ? {role: 'toolResult', toolCallId: id, toolName: 'c2v_check', content: [{type: 'text', text: `GEOMETRY CHECK: ${k} defects\n` + 'detail\n'.repeat(30)}]}
    : {role: 'toolResult', toolCallId: id, toolName: kind, content: [{type: 'text', text: `Updated ${file}`}]};
  return [{role: 'assistant', content: [{type: 'text', text: `turn ${k}`}, call]}, result];
};

const selfTest = () => {
  const s = 4;
  const w = 2;
  assert.equal(boundary(5, s, w), 0);
  assert.equal(boundary(6, s, w), 4);
  assert.equal(boundary(9, s, w), 4);
  assert.equal(boundary(10, s, w), 8);
  const head = [{role: 'user', content: 'Topic brief: the quadratic formula'}];
  const history = [];
  let prevPrefix = null;
  let prevBoundary = -1;
  let reused = 0;
  for (let k = 1; k <= 18; k++) {
    history.push(...turn(k));
    const msgs = [...head, ...history];
    const out = compactContext(msgs, {mode: 'compact', stride: s, window: w});
    const b = boundary(k, s, w);
    const {turns} = splitTurns(msgs);
    const tailStart = out.length - turns.slice(b).flat().length;
    // The latest turns stay verbatim.
    assert.deepEqual(out.slice(tailStart), turns.slice(b).flat());
    assert.ok(k - b >= Math.min(k, w), `at least ${w} verbatim turns`);
    const prefix = JSON.stringify(out.slice(0, tailStart));
    if (b === prevBoundary && prevPrefix !== null) {
      assert.equal(prefix, prevPrefix, `prefix must stay byte-identical inside an epoch (k=${k})`);
      reused++;
    }
    // Superseded drafts and resolved diagnostics in the prefix are folded into one-liners.
    if (b > 0) {
      const pre = out.slice(head.length, tailStart);
      const edits = pre.flatMap((m) => (m.role === 'assistant' ? m.content : [])).filter((c) => c.type === 'toolCall' && (c.name === 'write' || c.name === 'edit'));
      const lastWrite = edits.map((c) => c.name).lastIndexOf('write');
      const superseded = (c) => String(c.arguments.content ?? c.arguments.edits ?? '').startsWith('[superseded');
      assert.ok(edits.slice(0, Math.max(0, lastWrite)).every(superseded), 'drafts before the last rewrite are folded');
      assert.ok(edits.slice(Math.max(0, lastWrite)).every((c) => !superseded(c)), 'last rewrite and later edits are kept');
      const checks = pre.filter((m) => m.role === 'toolResult' && m.toolName === 'c2v_check');
      assert.ok(checks.slice(0, -1).every((m) => m.content[0].text.startsWith('[c2v_check, resolved later]')));
      assert.ok(JSON.stringify(out).length < JSON.stringify(msgs).length);
    }
    prevPrefix = prefix;
    prevBoundary = b;
  }
  const full = compactContext([...head, ...history], {mode: 'full', stride: s, window: w});
  assert.equal(full.length, head.length + history.length);
  console.log(`compact self-test ok (18 turns, ${reused} requests reused an identical compacted prefix)`);
};

const replay = (file) => {
  const stride = opt('stride', 4);
  const window = opt('window', 2);
  const messages = [];
  for (const line of fs.readFileSync(file, 'utf8').split('\n')) {
    if (!line.trim()) {
      continue;
    }
    const e = JSON.parse(line);
    if (e.type === 'message' && e.message && e.message.role !== 'system') {
      messages.push(e.message);
    }
  }
  let prev = '';
  let prevFull = '';
  const rows = [];
  for (let i = 0; i < messages.length; i++) {
    if (messages[i].role !== 'assistant') {
      continue;
    }
    const ctx = messages.slice(0, i);
    const compact = JSON.stringify(compactContext(ctx, {mode: 'compact', stride, window}));
    const full = JSON.stringify(ctx);
    rows.push({
      request: rows.length + 1,
      fullChars: full.length,
      compactChars: compact.length,
      fullPrefix: prevFull ? lcp(prevFull, full) / full.length : 0,
      compactPrefix: prev ? lcp(prev, compact) / compact.length : 0,
    });
    prev = compact;
    prevFull = full;
  }
  console.log(`${path.basename(file)}: ${rows.length} requests (stride ${stride}, window ${window})`);
  console.log('req  full_chars  compact_chars  full_lcp  compact_lcp');
  for (const r of rows) {
    console.log(`${String(r.request).padStart(3)}  ${String(r.fullChars).padStart(10)}  ${String(r.compactChars).padStart(13)}  ${(r.fullPrefix * 100).toFixed(1).padStart(7)}%  ${(r.compactPrefix * 100).toFixed(1).padStart(10)}%`);
  }
};

if (args.includes('--self-test')) {
  selfTest();
} else if (args[0]) {
  replay(args[0]);
} else {
  console.error('usage: compact_replay.mjs --self-test | <session.jsonl> [--stride 4 --window 2]');
  process.exit(1);
}
