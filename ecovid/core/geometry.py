"""Geometry checks on the structured scene layout recorded by DirectProbe.

A probe frame is {"f", "t", "W", "H", "bg", "items": [...]} where each item has
kind k (text | shape | box | img), stable key, box x/y/w/h, effective opacity o,
recorded ancestors a, and for text: font size fs, color c, background bg and
occlusion occ = [occluder id, fraction of sample points covered].
"""
from __future__ import annotations

from dataclasses import dataclass, field

TAU_OVERLAP = 0.03      # rho_ov threshold between co-visible text boxes
TAU_OCCLUDE = 0.34      # share of text sample points covered by an opaque element
TAU_OUT_SHAPE = 0.10    # non-text elements may bleed slightly off-canvas
MIN_OPACITY = 0.35      # fainter elements are mid-fade and not checked for collisions
MIN_CONTRAST = 2.5
CLEARANCE = 16
MARGIN = 60

SPATIAL = ("overlap", "occlusion", "overflow")
VISUAL = ("contrast", "small_text")


@dataclass
class Defect:
    type: str
    keys: tuple[str, ...]
    names: tuple[str, ...]
    ratio: float
    boxes: tuple[tuple[float, float, float, float], ...]
    detail: dict = field(default_factory=dict)


def box(it: dict) -> tuple[float, float, float, float]:
    return (float(it["x"]), float(it["y"]), float(it["w"]), float(it["h"]))


def area(b) -> float:
    return max(0.0, b[2]) * max(0.0, b[3])


def intersection(a, b) -> tuple[float, float, float, float]:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (x0, y0, max(0.0, x1 - x0), max(0.0, y1 - y0))


def overlap_ratio(a, b) -> float:
    """rho_ov = |Bi ∩ Bj| / min(|Bi|, |Bj|)."""
    denom = min(area(a), area(b))
    return area(intersection(a, b)) / denom if denom > 0 else 0.0


def out_ratio(b, width: float, height: float, tol: float = 1.0) -> float:
    """rho_out = |Bi \\ Ω| / |Bi| with a 1 px tolerance."""
    canvas = (-tol, -tol, width + 2 * tol, height + 2 * tol)
    a = area(b)
    return (a - area(intersection(b, canvas))) / a if a > 0 else 0.0


def hex_rgb(h: str | None) -> tuple[float, float, float] | None:
    if not h or not h.startswith("#") or len(h) != 7:
        return None
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5))  # type: ignore[return-value]


def luminance(rgb) -> float:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str | None, bg: str | None) -> float | None:
    a, b = hex_rgb(fg), hex_rgb(bg)
    if a is None or b is None:
        return None
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def related(a: dict, b: dict) -> bool:
    return b["i"] in (a.get("a") or []) or a["i"] in (b.get("a") or [])


def frame_defects(frame: dict, visual: bool = True, min_font: float | None = None) -> list[Defect]:
    width, height = float(frame.get("W", 1280)), float(frame.get("H", 720))
    items = frame.get("items") or []
    by_id = {it["i"]: it for it in items}
    font_floor = min_font if min_font is not None else 24.0 * height / 720.0
    visible = [it for it in items if it.get("o", 1) >= MIN_OPACITY and it["w"] >= 2 and it["h"] >= 2]
    texts = [it for it in visible if it["k"] == "text"]
    out: list[Defect] = []

    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            if related(a, b):
                continue
            r = overlap_ratio(box(a), box(b))
            if r > TAU_OVERLAP:
                out.append(Defect("overlap", (a["key"], b["key"]), (a["n"], b["n"]), r, (box(a), box(b))))

    for t in texts:
        occ = t.get("occ")
        if not occ or occ[1] < TAU_OCCLUDE:
            continue
        other = by_id.get(occ[0])
        if other is None or related(t, other):
            continue
        out.append(Defect("occlusion", (t["key"], other["key"]), (t["n"], other["n"]), float(occ[1]), (box(t), box(other))))

    for t in texts:
        cut = t.get("cl")
        if cut and cut > 0.02:
            out.append(Defect("overflow", (t["key"],), (t["n"],), float(cut), (box(t),), {"clipped": round(cut * 100)}))

    for it in visible:
        if it["k"] != "text" and area(box(it)) >= 0.85 * width * height:
            continue
        if it["k"] == "box" and not it.get("solid"):
            continue  # translucent or gradient-only backgrounds are decoration; nothing is cut off
        r = out_ratio(box(it), width, height)
        limit = 0.0 if it["k"] == "text" else TAU_OUT_SHAPE
        if r > limit + 1e-6:
            x, y, w, h = box(it)
            sides = {
                "left": round(max(0.0, -x)),
                "top": round(max(0.0, -y)),
                "right": round(max(0.0, x + w - width)),
                "bottom": round(max(0.0, y + h - height)),
            }
            out.append(Defect("overflow", (it["key"],), (it["n"],), r, (box(it),), {"sides": {k: v for k, v in sides.items() if v}}))

    if visual:
        for t in texts:
            if t.get("o", 1) < 0.9:
                continue
            fs = t.get("fs")
            if fs and fs + 0.25 < font_floor:
                out.append(Defect("small_text", (t["key"],), (t["n"],), float(fs), (box(t),), {"min": font_floor}))
            cr = contrast_ratio(t.get("c"), t.get("bg"))
            if cr is not None and cr < MIN_CONTRAST:
                out.append(Defect("contrast", (t["key"],), (t["n"],), cr, (box(t),), {"fg": t.get("c"), "bg": t.get("bg")}))
    return out


def layout_signature(frame: dict) -> dict[str, tuple]:
    sig: dict[str, tuple] = {}
    for it in frame.get("items") or []:
        if it.get("o", 1) < 0.02:
            continue
        sig[it["key"]] = (it["x"], it["y"], it["w"], it["h"], it.get("o", 1))
    return sig


def changed_keys(prev: dict[str, tuple] | None, cur: dict[str, tuple], tol_px: float = 1.5, tol_o: float = 0.05) -> set[str]:
    if prev is None:
        return set(cur)
    keys = set(prev) | set(cur)
    moved = set()
    for k in keys:
        a, b = prev.get(k), cur.get(k)
        if a is None or b is None:
            moved.add(k)
            continue
        if max(abs(a[i] - b[i]) for i in range(4)) > tol_px or abs(a[4] - b[4]) > tol_o:
            moved.add(k)
    return moved


def motion(frames: list[dict]) -> list[set[str]]:
    """Keys that appeared, vanished, moved or faded since the previous sample."""
    out: list[set[str]] = []
    prev = None
    for fr in frames:
        sig = layout_signature(fr)
        out.append(changed_keys(prev, sig) if prev is not None else set())
        prev = sig
    return out


def rest_frames(frames: list[dict], min_rest: float = 0.5) -> list[int]:
    """Indices of frames inside still intervals lasting at least min_rest seconds."""
    moves = motion(frames)
    rest: list[int] = []
    run: list[int] = []

    def flush() -> None:
        if len(run) >= 2 and frames[run[-1]]["t"] - frames[run[0]]["t"] >= min_rest - 1e-6:
            rest.extend(run)

    for idx in range(len(frames)):
        if idx == 0 or moves[idx]:
            flush()
            run = [idx]
        else:
            run.append(idx)
    flush()
    return rest


def static_defect_rate(frames: list[dict], min_rest: float = 0.5) -> tuple[float, int, int]:
    """Def. = share of rest frames with any spatial defect (overlap, occlusion, overflow)."""
    idx = rest_frames(frames, min_rest)
    if not idx:
        return 0.0, 0, 0
    bad = sum(1 for i in idx if frame_defects(frames[i], visual=False))
    return bad / len(idx), bad, len(idx)


def sentence_of(t: float, sentences: list[dict]) -> str | None:
    cur = None
    for s in sentences:
        if s["start"] <= t + 1e-3:
            cur = s["id"]
        else:
            break
    return cur
