"""Pre-TTS syntax gate for script.md.

Every spoken sentence must begin with its own state anchor ``[[s1]]``,
``[[s2]]``, ... in order; optional ``[[hl:name]]`` anchors mark emphasis
moments inside a sentence. Drafts with missing, duplicate or out-of-order
anchors are rejected before any speech is synthesized.

usage: python -m core.script_anchors script.md [--json] [--strip]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field

ANCHOR_RE = re.compile(r"\[\[\s*(s\d+|hl:[A-Za-z0-9_\-]+)\s*\]\]")
ANY_BRACKET_RE = re.compile(r"\[\[([^\]]*)\]\]")
CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
ABBREVIATIONS = {
    "e.g", "i.e", "vs", "etc", "dr", "mr", "mrs", "ms", "prof", "fig", "no", "eq", "approx", "st", "jr", "sr", "u.s", "a.m", "p.m",
}


@dataclass
class Highlight:
    name: str
    offset: int  # character offset inside the sentence text


@dataclass
class Sentence:
    id: str
    text: str
    highlights: list[Highlight] = field(default_factory=list)


@dataclass
class GateResult:
    ok: bool
    errors: list[str]
    sentences: list[Sentence]
    lang: str

    def to_json(self) -> dict:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "lang": self.lang,
            "sentences": [
                {"id": s.id, "text": s.text, "highlights": [{"name": h.name, "offset": h.offset} for h in s.highlights]}
                for s in self.sentences
            ],
        }


def detect_lang(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "en"
    cjk = sum(1 for c in letters if CJK_RE.match(c))
    return "zh" if cjk / len(letters) > 0.3 else "en"


def _clean(raw: str) -> str:
    raw = re.sub(r"<!--.*?-->", " ", raw, flags=re.S)
    lines = []
    for line in raw.splitlines():
        s = line.strip()
        if s.startswith("#") or s.startswith("```"):
            continue
        s = re.sub(r"^[-*>]\s+", "", s)
        s = s.replace("**", "").replace("__", "")
        lines.append(s)
    return "\n".join(lines)


_END = "。！？!?.…"
_CLOSE = "\"'”’)）」』"


def split_sentences(text: str) -> list[str]:
    """Split plain prose into sentences (English and Chinese punctuation)."""
    text = re.sub(r"\s+", " ", text).strip()
    out: list[str] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] not in _END:
            i += 1
            continue
        j = i + 1
        while j < n and (text[j] in _END or text[j] in _CLOSE):
            j += 1
        if j >= n:
            break
        run = text[i:j]
        if any(c in "。！？" for c in run):
            boundary = True
        elif text[j] != " ":
            boundary = False
        elif text[i] in "!?…":
            boundary = True
        else:
            before = text[start:i]
            m = re.search(r"([A-Za-z][A-Za-z.]*)$", before)
            word = m.group(1).lower() if m else ""
            initial = len(word) == 1 and before[-1:].isupper()
            boundary = word not in ABBREVIATIONS and not initial
        if boundary:
            out.append(text[start:j].strip())
            start = j
        i = j
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return [s for s in out if s]


def check_script(raw: str) -> GateResult:
    text = _clean(raw)
    lang = detect_lang(ANCHOR_RE.sub(" ", text))
    errors: list[str] = []

    for m in ANY_BRACKET_RE.finditer(text):
        if not ANCHOR_RE.fullmatch(m.group(0)):
            errors.append(f'Malformed anchor "{m.group(0)}": use [[sN]] for sentences or [[hl:name]] for highlights.')

    tokens = list(ANCHOR_RE.finditer(text))
    sentence_tokens = [m for m in tokens if m.group(1).startswith("s")]
    if not sentence_tokens:
        errors.append("No sentence anchors found: begin every sentence with [[s1]], [[s2]], ...")
        return GateResult(False, errors, [], lang)

    lead = ANCHOR_RE.sub("", text[: sentence_tokens[0].start()]).strip()
    if lead:
        errors.append(f'Text before [[s1]] has no anchor: "{lead[:60]}".')

    seen: set[str] = set()
    for idx, m in enumerate(sentence_tokens, start=1):
        name = m.group(1)
        if name in seen:
            errors.append(f"Duplicate anchor [[{name}]].")
        seen.add(name)
        if name != f"s{idx}":
            errors.append(f"Anchor #{idx} is [[{name}]]; expected [[s{idx}]] (anchors must be s1, s2, ... in order).")

    sentences: list[Sentence] = []
    hl_names: set[str] = set()
    for idx, m in enumerate(sentence_tokens):
        end = sentence_tokens[idx + 1].start() if idx + 1 < len(sentence_tokens) else len(text)
        segment = text[m.end():end]
        pieces: list[str] = []
        highlights: list[Highlight] = []
        pos = 0
        for t in ANCHOR_RE.finditer(segment):
            pieces.append(segment[pos:t.start()])
            name = t.group(1)
            if name.startswith("hl:"):
                if name in hl_names:
                    errors.append(f"Duplicate highlight anchor [[{name}]].")
                hl_names.add(name)
                so_far = re.sub(r"\s+", " ", "".join(pieces)).lstrip()
                highlights.append(Highlight(name, len(so_far)))
            pos = t.end()
        pieces.append(segment[pos:])
        sentence_text = re.sub(r"\s+", " ", "".join(pieces)).strip()
        sid = m.group(1)
        if not sentence_text:
            errors.append(f"[[{sid}]] has no sentence after it.")
        else:
            parts = split_sentences(sentence_text)
            if len(parts) > 1:
                errors.append(
                    f'[[{sid}]] covers {len(parts)} sentences; give each sentence its own anchor '
                    f'(second sentence starts "{parts[1][:40]}").'
                )
        for h in highlights:
            if h.offset >= len(sentence_text.rstrip("。！？!?. ")):
                errors.append(f"[[{h.name}]] in [[{sid}]] must precede the word it highlights.")
        sentences.append(Sentence(sid, sentence_text, highlights))

    return GateResult(not errors, errors, sentences, lang)


def plain_sentences(raw: str) -> list[str]:
    """Anchor-free sentences, for the manual-timing baseline."""
    text = ANCHOR_RE.sub(" ", _clean(raw))
    return split_sentences(text)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script")
    ap.add_argument("--json", action="store_true", help="print the full gate result as JSON")
    ap.add_argument("--strip", action="store_true", help="print anchor-free sentences, one per line")
    a = ap.parse_args(argv)
    raw = open(a.script, encoding="utf-8").read()
    if a.strip:
        print("\n".join(plain_sentences(raw)))
        return 0
    res = check_script(raw)
    if a.json:
        print(json.dumps(res.to_json(), ensure_ascii=False, indent=1))
    elif res.ok:
        print(f"script ok: {len(res.sentences)} sentences ({res.lang})")
    else:
        print("script rejected before speech synthesis:")
        for e in res.errors:
            print(f"- {e}")
    return 0 if res.ok else 1


if __name__ == "__main__":
    sys.exit(main())
