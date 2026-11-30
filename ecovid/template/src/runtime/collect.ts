// Structured scene-layout collector shared by every carrier. It runs inside the
// page, walks the element tree under `root` and returns the boxes, stacking,
// styling, clipping and occlusion of every visible text, shape, box and image.
// Coordinates are in composition pixels (width x height).

type Rgba = [number, number, number, number];

export type ProbeItem = {
  i: number;
  k: 'text' | 'shape' | 'box' | 'img';
  n: string;
  key: string;
  x: number;
  y: number;
  w: number;
  h: number;
  o: number;
  z: number;
  a?: number[];
  s?: string;
  fs?: number;
  c?: string;
  bg?: string;
  occ?: [number, number];
  cl?: number;
  solid?: boolean;
};

const GEOMETRY = new Set(['rect', 'circle', 'ellipse', 'path', 'polygon', 'polyline', 'line']);
const MEDIA = new Set(['img', 'video', 'canvas', 'image']);
const SKIP = new Set(['script', 'style', 'audio', 'defs', 'clippath', 'mask', 'lineargradient', 'radialgradient', 'title', 'desc', 'metadata', 'symbol', 'marker', 'pattern', 'filter']);

const colorCache = new Map<string, Rgba | null>();
let colorCtx: CanvasRenderingContext2D | null = null;

const parseColor = (raw: string | null | undefined): Rgba | null => {
  if (!raw || raw === 'none' || raw === 'transparent' || raw.startsWith('url(')) {
    return raw === 'transparent' ? [0, 0, 0, 0] : null;
  }
  const hit = colorCache.get(raw);
  if (hit !== undefined) {
    return hit;
  }
  let out: Rgba | null = null;
  const m = raw.match(/^rgba?\(([^)]+)\)$/);
  if (m) {
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map((v) => (v.endsWith('%') ? parseFloat(v) / 100 : parseFloat(v)));
    out = [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
  } else {
    if (!colorCtx) {
      const cv = document.createElement('canvas');
      cv.width = 1;
      cv.height = 1;
      colorCtx = cv.getContext('2d', {willReadFrequently: true});
    }
    if (colorCtx) {
      colorCtx.clearRect(0, 0, 1, 1);
      colorCtx.fillStyle = '#000';
      colorCtx.fillStyle = raw;
      colorCtx.fillRect(0, 0, 1, 1);
      const d = colorCtx.getImageData(0, 0, 1, 1).data;
      out = [d[0], d[1], d[2], d[3] / 255];
    }
  }
  colorCache.set(raw, out);
  return out;
};

const hex = (c: Rgba): string =>
  '#' + [c[0], c[1], c[2]].map((v) => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, '0')).join('');

const round = (v: number): number => Math.round(v * 2) / 2;

const ownText = (el: Element): string => {
  let s = '';
  for (const n of Array.from(el.childNodes)) {
    if (n.nodeType === 3) {
      s += n.textContent ?? '';
    }
  }
  return s.replace(/\s+/g, ' ').trim();
};

const textRect = (el: Element): DOMRect | null => {
  const tag = el.tagName.toLowerCase();
  if (tag === 'text' || (el as HTMLElement).dataset?.tex === '1' || el.classList?.contains('katex')) {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 ? r : null;
  }
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const n of Array.from(el.childNodes)) {
    if (n.nodeType !== 3 || !(n.textContent ?? '').trim()) {
      continue;
    }
    const range = document.createRange();
    range.selectNodeContents(n);
    for (const r of Array.from(range.getClientRects())) {
      if (r.width <= 0 || r.height <= 0) {
        continue;
      }
      x0 = Math.min(x0, r.left);
      y0 = Math.min(y0, r.top);
      x1 = Math.max(x1, r.right);
      y1 = Math.max(y1, r.bottom);
    }
  }
  return x1 > x0 && y1 > y0 ? new DOMRect(x0, y0, x1 - x0, y1 - y0) : null;
};

export const collectLayout = (root: HTMLElement, width: number, height: number) => {
  const rootRect = root.getBoundingClientRect();
  const scale = rootRect.width > 0 ? rootRect.width / width : 1;
  const opacityCache = new Map<Element, number>();
  const effOpacity = (el: Element | null): number => {
    if (!el || el === root) {
      return 1;
    }
    const cached = opacityCache.get(el);
    if (cached !== undefined) {
      return cached;
    }
    const cs = getComputedStyle(el);
    let o = parseFloat(cs.opacity || '1');
    if (cs.visibility === 'hidden' || cs.display === 'none') {
      o = 0;
    }
    const v = o * effOpacity(el.parentElement);
    opacityCache.set(el, v);
    return v;
  };

  const canvasEl = root.querySelector('[data-canvas]') ?? root;
  const canvasBg = parseColor(canvasEl ? getComputedStyle(canvasEl).backgroundColor : null);
  const baseBg: Rgba = canvasBg && canvasBg[3] > 0.5 ? canvasBg : [255, 255, 255, 1];

  // Visible region after inner clipping (overflow:hidden containers, nested <svg>
  // viewports, clip-path). The canvas itself is excluded so that content running
  // off the frame is still reported as an overflow.
  const intersect = (a: DOMRect | null, b: DOMRect | null): DOMRect | null => {
    if (!a) {
      return b;
    }
    if (!b) {
      return a;
    }
    const x0 = Math.max(a.left, b.left);
    const y0 = Math.max(a.top, b.top);
    const x1 = Math.min(a.right, b.right);
    const y1 = Math.min(a.bottom, b.bottom);
    return new DOMRect(x0, y0, Math.max(0, x1 - x0), Math.max(0, y1 - y0));
  };
  const clipPathRect = (target: Element): DOMRect | null => {
    const ref = target.getAttribute('clip-path') || (target as HTMLElement).style?.clipPath || '';
    const m = ref.match(/url\(["']?#([^"')]+)["']?\)/);
    const cp = m ? document.getElementById(m[1]) : null;
    if (!cp || !(target instanceof SVGGraphicsElement)) {
      return null;
    }
    const ctm = target.getScreenCTM();
    if (!ctm) {
      return null;
    }
    let out: DOMRect | null = null;
    for (const child of Array.from(cp.children)) {
      let bb: {x: number; y: number; width: number; height: number} | null = null;
      if (child.tagName.toLowerCase() === 'rect') {
        const num = (k: string) => parseFloat(child.getAttribute(k) || '0');
        bb = {x: num('x'), y: num('y'), width: num('width'), height: num('height')};
      } else if (child instanceof SVGGraphicsElement) {
        try {
          bb = child.getBBox();
        } catch {
          bb = null;
        }
      }
      if (!bb || bb.width <= 0 || bb.height <= 0) {
        continue;
      }
      const pts = [
        new DOMPoint(bb.x, bb.y),
        new DOMPoint(bb.x + bb.width, bb.y),
        new DOMPoint(bb.x, bb.y + bb.height),
        new DOMPoint(bb.x + bb.width, bb.y + bb.height),
      ].map((p) => p.matrixTransform(ctm));
      const xs = pts.map((p) => p.x);
      const ys = pts.map((p) => p.y);
      const r = new DOMRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
      out = out ? new DOMRect(Math.min(out.left, r.left), Math.min(out.top, r.top), Math.max(out.right, r.right) - Math.min(out.left, r.left), Math.max(out.bottom, r.bottom) - Math.min(out.top, r.top)) : r;
    }
    return out;
  };
  const hasClipPath = (el: Element): boolean =>
    el instanceof SVGElement && Boolean(el.getAttribute('clip-path') || (el as unknown as HTMLElement).style?.clipPath);
  const contentClipCache = new Map<Element, DOMRect | null>();
  // Clip region applied to the children of p.
  const contentClip = (p: Element | null): DOMRect | null => {
    if (!p || p === root || p === canvasEl) {
      return null;
    }
    if (contentClipCache.has(p)) {
      return contentClipCache.get(p) ?? null;
    }
    let clip = contentClip(p.parentElement);
    const cs = getComputedStyle(p);
    const svgViewport = p instanceof SVGSVGElement && cs.overflow !== 'visible';
    const htmlClip = !(p instanceof SVGElement) && (cs.overflowX !== 'visible' || cs.overflowY !== 'visible');
    if (svgViewport || htmlClip) {
      clip = intersect(clip, p.getBoundingClientRect());
    }
    if (hasClipPath(p)) {
      clip = intersect(clip, clipPathRect(p));
    }
    contentClipCache.set(p, clip);
    return clip;
  };
  const clipOf = (el: Element): DOMRect | null => {
    const inherited = contentClip(el.parentElement);
    return hasClipPath(el) ? intersect(inherited, clipPathRect(el)) : inherited;
  };

  const itemOf = new Map<Element, ProbeItem>();
  const boxOf = new Map<Element, ProbeItem>();
  const items: ProbeItem[] = [];
  const textEls: Element[] = [];
  const all = Array.from(root.querySelectorAll('*'));
  const canvasArea = width * height;

  const nameOf = (el: Element, fallback: string): string => {
    const owner = el.closest('[data-el],[data-c2v-id]');
    const nm = owner && root.contains(owner) ? owner.getAttribute('data-el') || owner.getAttribute('data-c2v-id') : null;
    return nm ? (owner === el ? nm : `${nm}/${fallback}`) : fallback;
  };

  const push = (el: Element, k: ProbeItem['k'], full: DOMRect, extra: Partial<ProbeItem>, z: number) => {
    const clip = clipOf(el);
    const r = clip ? intersect(full, clip) ?? full : full;
    const fullArea = full.width * full.height;
    const cut = fullArea > 0 ? 1 - (r.width * r.height) / fullArea : 0;
    const x = (r.left - rootRect.left) / scale;
    const y = (r.top - rootRect.top) / scale;
    const w = r.width / scale;
    const h = r.height / scale;
    if (w * h < 1) {
      return null;
    }
    if (k === 'text' && cut > 0.02) {
      extra = {...extra, cl: Math.round(cut * 100) / 100};
    }
    if (k !== 'text' && w * h >= 0.85 * canvasArea) {
      return null;
    }
    const tag = el.tagName.toLowerCase();
    const n = extra.n ?? nameOf(el, tag);
    const item: ProbeItem = {
      i: items.length,
      k,
      n,
      key: `${n}|${k}|${extra.s ?? tag}`,
      x: round(x),
      y: round(y),
      w: round(w),
      h: round(h),
      o: Math.round(effOpacity(el) * 100) / 100,
      z,
      ...extra,
    };
    items.push(item);
    return item;
  };

  all.forEach((el, z) => {
    const tag = el.tagName.toLowerCase();
    if (SKIP.has(tag)) {
      return;
    }
    const texWrapper = (el as HTMLElement).dataset?.tex === '1';
    const katexRoot = el.classList?.contains('katex') && !el.parentElement?.closest('.katex, [data-tex]');
    if (!texWrapper && !katexRoot && el.closest('.katex, [data-tex]')) {
      return;
    }
    if (tag === 'tspan' || el.closest('text') !== null && tag !== 'text') {
      return;
    }
    const o = effOpacity(el);
    if (o < 0.02) {
      return;
    }
    const cs = getComputedStyle(el);
    const isSvg = el instanceof SVGElement;
    const isTex = texWrapper || katexRoot;
    const texSource = texWrapper ? el.getAttribute('data-src') : el.querySelector('annotation')?.textContent;
    const txt = isTex ? (texSource || el.textContent || '').replace(/\s+/g, ' ').trim() : ownText(el);

    if (txt && (isTex || tag === 'text' || !isSvg)) {
      const r = textRect(el);
      if (r) {
        const color = parseColor(isSvg ? cs.fill : cs.color);
        let fs = parseFloat(cs.fontSize || '0');
        if (isSvg) {
          const ctm = (el as SVGGraphicsElement).getScreenCTM?.();
          fs = fs * (ctm ? Math.hypot(ctm.a, ctm.b) : 1);
        }
        const item = push(el, 'text', r, {
          n: nameOf(el, `"${txt.slice(0, 24)}"`),
          s: txt.slice(0, 40),
          fs: Math.round((fs / scale) * 10) / 10,
          c: color ? hex(color) : undefined,
        }, z);
        if (item) {
          itemOf.set(el, item);
          textEls.push(el);
        }
      }
    }
    if (isTex) {
      return;
    }
    if (isSvg && GEOMETRY.has(tag)) {
      const fill = parseColor(cs.fill);
      const stroke = parseColor(cs.stroke);
      const fillA = fill ? fill[3] * parseFloat(cs.fillOpacity || '1') : 0;
      const strokeA = stroke && parseFloat(cs.strokeWidth || '0') > 0 ? stroke[3] * parseFloat(cs.strokeOpacity || '1') : 0;
      if (fillA > 0.02 || strokeA > 0.02) {
        const item = push(el, 'shape', el.getBoundingClientRect(), {
          solid: fillA * o >= 0.35,
          bg: fill && fillA > 0.02 ? hex(fill) : undefined,
        }, z);
        if (item) {
          itemOf.set(el, item);
        }
      }
      return;
    }
    if (MEDIA.has(tag)) {
      const item = push(el, 'img', el.getBoundingClientRect(), {solid: o >= 0.35}, z);
      if (item) {
        itemOf.set(el, item);
      }
      return;
    }
    if (!isSvg) {
      const bg = parseColor(cs.backgroundColor);
      const hasBgImage = cs.backgroundImage && cs.backgroundImage !== 'none';
      if ((bg && bg[3] >= 0.35) || hasBgImage) {
        const item = push(el, 'box', el.getBoundingClientRect(), {
          solid: o * (bg ? bg[3] : 1) >= 0.35,
          bg: bg && bg[3] >= 0.35 ? hex(bg) : undefined,
        }, z);
        if (item) {
          boxOf.set(el, item);
          if (!itemOf.has(el)) {
            itemOf.set(el, item);
          }
        }
      }
    }
  });

  // Recorded ancestors, so containers are never reported against their own content.
  const ancestorsOf = (el: Element, self: ProbeItem): number[] => {
    const anc: number[] = [];
    const ownBox = boxOf.get(el);
    if (ownBox && ownBox !== self) {
      anc.push(ownBox.i);
    }
    let p = el.parentElement;
    while (p && p !== root) {
      for (const a of [itemOf.get(p), boxOf.get(p)]) {
        if (a && !anc.includes(a.i)) {
          anc.push(a.i);
        }
      }
      p = p.parentElement;
    }
    return anc;
  };
  for (const [el, item] of [...itemOf.entries(), ...boxOf.entries()]) {
    const anc = ancestorsOf(el, item);
    if (anc.length) {
      item.a = anc;
    }
  }

  const paints = (el: Element): boolean => {
    const tag = el.tagName.toLowerCase();
    if (el instanceof SVGElement) {
      if (GEOMETRY.has(tag)) {
        const it = itemOf.get(el);
        return Boolean(it?.solid);
      }
      return MEDIA.has(tag);
    }
    if (MEDIA.has(tag)) {
      return true;
    }
    return Boolean(boxOf.get(el)?.solid);
  };

  const owningItem = (el: Element): ProbeItem | undefined => {
    let p: Element | null = el;
    while (p && p !== root) {
      const it = boxOf.get(p) ?? itemOf.get(p);
      if (it) {
        return it;
      }
      p = p.parentElement;
    }
    return undefined;
  };

  const bgBelow = (el: Element, cx: number, cy: number): Rgba => {
    const stack = document.elementsFromPoint(cx, cy);
    const idx = stack.findIndex((s) => s === el || el.contains(s));
    if (idx >= 0) {
      for (const s of stack.slice(idx + 1)) {
        if (!root.contains(s)) {
          continue;
        }
        if (s instanceof SVGElement) {
          if (GEOMETRY.has(s.tagName.toLowerCase())) {
            const scs = getComputedStyle(s);
            const f = parseColor(scs.fill);
            if (f && f[3] * parseFloat(scs.fillOpacity || '1') * effOpacity(s) >= 0.5) {
              return f;
            }
          }
          continue;
        }
        const b = parseColor(getComputedStyle(s).backgroundColor);
        if (b && b[3] * effOpacity(s) >= 0.5) {
          return b;
        }
      }
      return baseBg;
    }
    let p = el.parentElement;
    while (p && p !== root) {
      const b = parseColor(getComputedStyle(p).backgroundColor);
      if (b && b[3] >= 0.5) {
        return b;
      }
      p = p.parentElement;
    }
    return baseBg;
  };

  for (const el of textEls) {
    const item = itemOf.get(el);
    if (!item) {
      continue;
    }
    const left = rootRect.left + item.x * scale;
    const top = rootRect.top + item.y * scale;
    const w = item.w * scale;
    const h = item.h * scale;
    item.bg = hex(bgBelow(el, left + w / 2, top + h / 2));
    let valid = 0;
    let hits = 0;
    const by = new Map<number, number>();
    for (const fx of [0.2, 0.5, 0.8]) {
      for (const fy of [0.25, 0.5, 0.75]) {
        const px = left + w * fx;
        const py = top + h * fy;
        if (px < 0 || py < 0 || px >= window.innerWidth || py >= window.innerHeight) {
          continue;
        }
        valid += 1;
        for (const s of document.elementsFromPoint(px, py)) {
          if (!root.contains(s) || s === root) {
            continue;
          }
          if (s === el || s.contains(el) || el.contains(s)) {
            break;
          }
          if (itemOf.get(s)?.k === 'text') {
            break;
          }
          if (paints(s) && effOpacity(s) >= 0.35) {
            const occ = owningItem(s);
            if (occ && !(item.a ?? []).includes(occ.i)) {
              hits += 1;
              by.set(occ.i, (by.get(occ.i) ?? 0) + 1);
            }
            break;
          }
        }
      }
    }
    if (valid > 0 && hits > 0) {
      const top1 = [...by.entries()].sort((p, q) => q[1] - p[1])[0][0];
      item.occ = [top1, Math.round((hits / valid) * 100) / 100];
    }
  }

  return {bg: hex(baseBg), items};
};
