"""OpenAI-compatible VLM judge client for evaluation.

Reads OPENAI_API_KEY, OPENAI_BASE_URL (default https://api.openai.com/v1), and
EVAL_JUDGE_MODEL (default OPENAI_MODEL or gpt-5.6) from the environment or ./.env.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_env(path: str = os.path.join(ROOT, ".env")) -> None:
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return
    for line in lines:
        m = re.match(r'\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(?:"([^"]*)"|\'([^\']*)\'|(\S*))\s*(?:#.*)?$', line)
        if m and m.group(1) not in os.environ:
            os.environ[m.group(1)] = next(g for g in m.groups()[1:] if g is not None)


_load_env()

BASE_URL = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
MODEL = os.environ.get("EVAL_JUDGE_MODEL") or os.environ.get("OPENAI_MODEL") or "gpt-5.6"
KEY = os.environ.get("OPENAI_API_KEY") or ""


def image_part(img) -> dict:
    """PIL image or path -> data-URL content part."""
    from PIL import Image

    if isinstance(img, str):
        img = Image.open(img)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85)
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}}


def video_part(path: str) -> dict:
    """mp4 file -> data-URL content part."""
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    return {"type": "video_url", "video_url": {"url": f"data:video/mp4;base64,{data}"}}


def text_part(text: str) -> dict:
    return {"type": "text", "text": text}


def ask(parts: list[dict], max_tokens: int = 2000, system: str | None = None, temperature: float | None = 0.0,
        retries: int = 4, model: str | None = None) -> tuple[str, int | None]:
    """Send one OpenAI-compatible chat completion request; returns (content, prompt_tokens)."""
    if not KEY:
        raise RuntimeError("OPENAI_API_KEY is not set (configure ./.env)")
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": parts}]
    body: dict = {"model": model or MODEL, "messages": messages, "max_tokens": max_tokens}
    if temperature is not None:
        body["temperature"] = temperature
    last: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(
            f"{BASE_URL}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                data = json.load(r)
            msg = data["choices"][0]["message"]
            return strip_thinking(msg.get("content") or ""), (data.get("usage") or {}).get("prompt_tokens")
        except (OSError, KeyError, json.JSONDecodeError) as err:
            last = err
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"judge request failed: {last}")


def chat(prompt: str, images: list | None = None, system: str | None = None, max_tokens: int = 512,
         temperature: float = 0.0, retries: int = 4, model: str | None = None) -> str:
    content: list[dict] = [image_part(i) for i in (images or [])]
    content.append(text_part(prompt))
    return ask(content, max_tokens, system, temperature, retries, model)[0]


def strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def parse_letter(text: str, letters: str = "ABCDE") -> str | None:
    text = strip_thinking(text)
    m = re.search(r"\b(?:answer|choice|option)\s*[:：]?\s*\(?([%s])\)?" % letters, text, re.I)
    if m:
        return m.group(1).upper()
    m = re.search(r"^\(?([%s])\)?[\s.:)]" % letters, text.strip() + " ")
    if m:
        return m.group(1).upper()
    found = re.findall(r"\b([%s])\b" % letters, text)
    return found[-1].upper() if found else None


def parse_json(text: str) -> dict | list | None:
    text = strip_thinking(text)
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    raw = m.group(1) if m else text
    start = min([i for i in (raw.find("{"), raw.find("[")) if i >= 0], default=-1)
    if start < 0:
        return None
    for end in range(len(raw), start, -1):
        try:
            return json.loads(raw[start:end])
        except json.JSONDecodeError:
            continue
    return None


def parse_json_as(text: str, want=list):
    """First JSON value of type `want` in the judge output; unwraps a single-element wrapper."""
    text = re.sub(r"```(?:json)?", "", strip_thinking(text)).strip()
    order = (("[", "]"), ("{", "}")) if want is list else (("{", "}"), ("[", "]"))
    for opener, closer in order:
        start, end = text.find(opener), text.rfind(closer)
        if start != -1 and end > start:
            chunk = text[start:end + 1]
            try:
                value = json.loads(chunk)
            except json.JSONDecodeError:
                try:
                    value = json.loads(re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", chunk))
                except json.JSONDecodeError:
                    continue
            if want is dict and isinstance(value, list):
                value = next((x for x in value if isinstance(x, dict)), None)
            if want is list and isinstance(value, dict):
                value = [value]
            if isinstance(value, want):
                return value
    raise ValueError(f"no JSON {want.__name__} in judge output: {text[:200]}")
