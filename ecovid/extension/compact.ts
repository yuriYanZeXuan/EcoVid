// Cache-aware context management (epoch compaction).
//
// The pruning boundary only moves at s-turn epoch boundaries and always leaves
// the latest w turns verbatim:
//   b_k = floor(max(0, k - w) / s) * s,   H~_k = Prune(H_1:b_k) || H_(b_k+1):k
// Prune() depends only on turns 1..b_k, so the compacted prefix stays
// byte-identical for s consecutive requests and its prefix KV cache is reused.

export type ContextMode = 'compact' | 'full';

export interface CompactOptions {
  mode: ContextMode;
  stride: number;
  window: number;
}

export interface CompactStats {
  turns: number;
  boundary: number;
  prunedBlocks: number;
}

type Block = {type: string; [key: string]: unknown};
type Message = {role: string; content?: unknown; toolCallId?: string; toolName?: string; [key: string]: unknown};

const DIAGNOSTIC_TOOLS = new Set(['c2v_check', 'c2v_render_direct', 'c2v_narrate']);
const WRITE_TOOLS = new Set(['write', 'edit']);
const LONG_RESULT = 600;

export const boundary = (k: number, stride: number, window: number): number => {
  const s = Math.max(1, Math.floor(stride));
  const w = Math.max(0, Math.floor(window));
  return Math.floor(Math.max(0, k - w) / s) * s;
};

// head = messages before the first assistant reply; each turn starts with an
// assistant message and carries the tool results (and user notes) that follow it.
export const splitTurns = (messages: Message[]): {head: Message[]; turns: Message[][]} => {
  const head: Message[] = [];
  const turns: Message[][] = [];
  for (const m of messages) {
    if (m.role === 'assistant') {
      turns.push([m]);
    } else if (turns.length === 0) {
      head.push(m);
    } else {
      turns[turns.length - 1].push(m);
    }
  }
  return {head, turns};
};

const blocks = (m: Message): Block[] => (Array.isArray(m.content) ? (m.content as Block[]) : []);

const textOf = (m: Message): string => {
  if (typeof m.content === 'string') {
    return m.content;
  }
  return blocks(m)
    .filter((b) => b.type === 'text')
    .map((b) => String(b.text ?? ''))
    .join('\n');
};

const lineCount = (s: string): number => (s ? s.split('\n').length : 0);

const pathOf = (args: Record<string, unknown> | undefined): string => String(args?.path ?? args?.file_path ?? args?.filePath ?? '');

const firstLine = (s: string, max = 160): string => {
  const line = s.split('\n').find((l) => l.trim()) ?? '';
  return line.length > max ? line.slice(0, max) + '…' : line;
};

const prune = (prefix: Message[][]): {turns: Message[][]; pruned: number} => {
  const calls = new Map<string, {name: string; args: Record<string, unknown>}>();
  // Index of the last full rewrite per file: earlier drafts and edits are superseded,
  // the last rewrite plus the edits applied after it are the latest working code.
  const order = new Map<string, number>();
  const lastWrite = new Map<string, number>();
  const lastDiagnostic = new Map<string, string>();
  let seq = 0;
  for (const turn of prefix) {
    for (const m of turn) {
      if (m.role === 'assistant') {
        for (const b of blocks(m)) {
          if (b.type !== 'toolCall') {
            continue;
          }
          const id = String(b.id);
          const name = String(b.name);
          const args = (b.arguments ?? {}) as Record<string, unknown>;
          calls.set(id, {name, args});
          order.set(id, seq++);
          if (name === 'write' && pathOf(args)) {
            lastWrite.set(pathOf(args), order.get(id)!);
          }
        }
      } else if (m.role === 'toolResult' && DIAGNOSTIC_TOOLS.has(String(m.toolName))) {
        lastDiagnostic.set(String(m.toolName), String(m.toolCallId));
      }
    }
  }

  let pruned = 0;
  const out = prefix.map((turn) =>
    turn.map((m) => {
      if (m.role === 'assistant') {
        let changed = false;
        const content = blocks(m).map((b) => {
          if (b.type !== 'toolCall' || !WRITE_TOOLS.has(String(b.name))) {
            return b;
          }
          const args = (b.arguments ?? {}) as Record<string, unknown>;
          const p = pathOf(args);
          const last = lastWrite.get(p);
          if (!p || last === undefined || (order.get(String(b.id)) ?? 0) >= last) {
            return b;
          }
          changed = true;
          pruned += 1;
          const body = String(args.content ?? args.newText ?? args.new_string ?? '');
          const note = b.name === 'write'
            ? `[superseded draft of ${p}: ${lineCount(body)} lines; a later version follows]`
            : `[superseded edit of ${p}; a later version follows]`;
          const slim: Record<string, unknown> = {path: p};
          if (b.name === 'write') {
            slim.content = note;
          } else {
            slim.edits = note;
          }
          return {...b, arguments: slim};
        });
        return changed ? {...m, content} : m;
      }
      if (m.role !== 'toolResult') {
        return m;
      }
      const name = String(m.toolName);
      const call = calls.get(String(m.toolCallId));
      const text = textOf(m);
      const hasImage = blocks(m).some((b) => b.type === 'image');
      let replacement: string | null = null;
      if (DIAGNOSTIC_TOOLS.has(name) && lastDiagnostic.get(name) !== String(m.toolCallId)) {
        replacement = `[${name}, resolved later] ${firstLine(text)}`;
      } else if (name === 'read') {
        const p = pathOf(call?.args);
        replacement = `[read ${p || 'file'}: ${lineCount(text)} lines omitted; read it again if needed]`;
      } else if (text.length > LONG_RESULT && name === 'bash') {
        replacement = `${firstLine(text, 300)}\n[${text.length} chars of output omitted]`;
      } else if (hasImage) {
        replacement = text ? `${text}\n[image omitted]` : '[image omitted]';
      }
      if (replacement === null) {
        return m;
      }
      pruned += 1;
      return {...m, content: [{type: 'text', text: replacement}]};
    }),
  );
  return {turns: out, pruned};
};

export const compactContext = <T>(messages: T[], opts: CompactOptions, stats?: CompactStats): T[] => {
  const msgs = messages as unknown as Message[];
  const {head, turns} = splitTurns(msgs);
  const b = opts.mode === 'compact' ? boundary(turns.length, opts.stride, opts.window) : 0;
  if (stats) {
    stats.turns = turns.length;
    stats.boundary = b;
    stats.prunedBlocks = 0;
  }
  if (b <= 0) {
    return messages;
  }
  const {turns: prefix, pruned} = prune(turns.slice(0, b));
  if (stats) {
    stats.prunedBlocks = pruned;
  }
  return [...head, ...prefix.flat(), ...turns.slice(b).flat()] as unknown as T[];
};
