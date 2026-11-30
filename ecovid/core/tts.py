"""Synthesize the narration and bind anchors to measured speech times.

usage: python -m core.tts --script script.md --out public [--lang en|zh]
                          [--voice NAME] [--rate +0%] [--plain]

Writes public/narration.mp3 (and narration.wav when ffmpeg is available) and
public/narration.json:
  anchors   {"s1": t, ..., "hl:name": t, "end": duration}
  sentences [{id, text, start, end}]   measured word-boundary intervals
  words     [{text, start, end}]
``--plain`` skips the anchor gate (manual-timing baseline): sentences are
split automatically and named s1..sM.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass

from .script_anchors import check_script, detect_lang, plain_sentences

VOICES = {
    "en": "en-US-AndrewMultilingualNeural",
    "zh": "zh-CN-XiaoxiaoNeural",
}


@dataclass
class Word:
    text: str
    start: float
    end: float
    char: int = -1


def script_digest(raw: str, voice: str, rate: str) -> str:
    return hashlib.sha1(f"{voice}|{rate}|{raw}".encode("utf-8")).hexdigest()


def build_text(sentences: list[str], lang: str) -> tuple[str, list[int]]:
    sep = "" if lang == "zh" else " "
    offsets: list[int] = []
    parts: list[str] = []
    pos = 0
    for i, s in enumerate(sentences):
        if i:
            parts.append(sep)
            pos += len(sep)
        offsets.append(pos)
        parts.append(s)
        pos += len(s)
    return "".join(parts), offsets


async def _synthesize(text: str, voice: str, rate: str, boundary: str) -> tuple[bytes, list[Word]]:
    import edge_tts

    comm = edge_tts.Communicate(text, voice, rate=rate, boundary=boundary)
    audio = bytearray()
    words: list[Word] = []
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
        elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
            start = chunk["offset"] / 1e7
            words.append(Word(chunk["text"], start, start + chunk["duration"] / 1e7))
    return bytes(audio), words


def synthesize(text: str, voice: str, rate: str, retries: int = 4) -> tuple[bytes, list[Word]]:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            audio, words = asyncio.run(_synthesize(text, voice, rate, "WordBoundary"))
            if audio and words:
                return audio, words
            last = RuntimeError("empty audio or no word boundaries")
        except Exception as err:
            last = err
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"edge-tts failed after {retries} attempts: {last}")


def align_words(text: str, words: list[Word]) -> None:
    """Attach character offsets in `text` to each boundary word."""
    cursor = 0
    low = text.lower()
    for w in words:
        token = w.text.strip()
        if not token:
            w.char = cursor
            continue
        idx = low.find(token.lower(), cursor)
        if idx < 0 or idx - cursor > 80:
            idx = low.find(token.lower()[:1], cursor) if token else -1
        if idx < 0:
            w.char = cursor
            continue
        w.char = idx
        cursor = idx + len(token)


def first_word_at(words: list[Word], char: int, stop: int | None = None) -> Word | None:
    for w in words:
        if w.char >= char and (stop is None or w.char < stop):
            return w
    return None


def audio_duration(path: str, words: list[Word]) -> float:
    if shutil.which("ffprobe"):
        try:
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                capture_output=True, text=True, timeout=60,
            ).stdout.strip()
            if out:
                return round(float(out), 3)
        except Exception:
            pass
    return round((words[-1].end if words else 0.0) + 0.4, 3)


def bind(sentences: list[str], ids: list[str], highlights: list[list[tuple[str, int]]], lang: str,
         voice: str, rate: str, out_dir: str, digest: str) -> dict:
    text, offsets = build_text(sentences, lang)
    audio, words = synthesize(text, voice, rate)
    align_words(text, words)
    os.makedirs(out_dir, exist_ok=True)
    mp3 = os.path.join(out_dir, "narration.mp3")
    with open(mp3, "wb") as f:
        f.write(audio)
    duration = audio_duration(mp3, words)
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ar", "44100", "-ac", "1",
                        os.path.join(out_dir, "narration.wav")], check=False, timeout=120)

    spans = []
    for i, (sid, sent) in enumerate(zip(ids, sentences)):
        lo = offsets[i]
        hi = offsets[i + 1] if i + 1 < len(offsets) else len(text) + 1
        inside = [w for w in words if lo <= w.char < hi]
        if inside:
            start, end = inside[0].start, inside[-1].end
        else:
            prev_end = spans[-1]["end"] if spans else 0.0
            start, end = prev_end, prev_end
        spans.append({"id": sid, "text": sent, "start": round(start, 3), "end": round(max(end, start), 3)})
    for i, s in enumerate(spans):
        if s["end"] <= s["start"]:
            nxt = spans[i + 1]["start"] if i + 1 < len(spans) else duration
            s["end"] = round(max(s["start"], nxt - 0.05), 3)

    anchors: dict[str, float] = {s["id"]: s["start"] for s in spans}
    for i, hls in enumerate(highlights):
        hi = offsets[i + 1] if i + 1 < len(offsets) else None
        for name, off in hls:
            w = first_word_at(words, offsets[i] + off, hi)
            anchors[name] = round(w.start if w else spans[i]["start"], 3)
    anchors["end"] = duration

    narration = {
        "version": 1,
        "audio": "narration.mp3",
        "duration": duration,
        "lang": lang,
        "voice": voice,
        "rate": rate,
        "script_sha1": digest,
        "anchors": anchors,
        "sentences": spans,
        "words": [{"text": w.text, "start": round(w.start, 3), "end": round(w.end, 3)} for w in words],
    }
    with open(os.path.join(out_dir, "narration.json"), "w", encoding="utf-8") as f:
        json.dump(narration, f, ensure_ascii=False, indent=1)
    return narration


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--script", default="script.md")
    ap.add_argument("--out", default="public")
    ap.add_argument("--lang", default="")
    ap.add_argument("--voice", default="")
    ap.add_argument("--rate", default="+0%")
    ap.add_argument("--plain", action="store_true", help="no anchor gate; split sentences automatically")
    a = ap.parse_args(argv)

    raw = open(a.script, encoding="utf-8").read()
    if a.plain:
        sentences = plain_sentences(raw)
        if not sentences:
            print(json.dumps({"ok": False, "errors": ["script.md is empty"]}))
            return 1
        ids = [f"s{i + 1}" for i in range(len(sentences))]
        highlights: list[list[tuple[str, int]]] = [[] for _ in sentences]
        lang = a.lang or detect_lang(" ".join(sentences))
    else:
        gate = check_script(raw)
        if not gate.ok:
            print(json.dumps({"ok": False, "errors": gate.errors}, ensure_ascii=False))
            return 1
        sentences = [s.text for s in gate.sentences]
        ids = [s.id for s in gate.sentences]
        highlights = [[(h.name, h.offset) for h in s.highlights] for s in gate.sentences]
        lang = a.lang or gate.lang
    voice = a.voice or VOICES.get(lang, VOICES["en"])
    digest = script_digest(raw, voice, a.rate)
    try:
        n = bind(sentences, ids, highlights, lang, voice, a.rate, a.out, digest)
    except Exception as err:
        print(json.dumps({"ok": False, "errors": [str(err)]}, ensure_ascii=False))
        return 2
    print(json.dumps({"ok": True, "duration": n["duration"], "sentences": len(n["sentences"]), "lang": lang, "voice": voice}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
