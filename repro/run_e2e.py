"""Batch end-to-end generation: topics x methods on one OpenAI-compatible model.

usage: python repro/run_e2e.py --bench eval/bench/bench60.json [--ids b01,b02 | --limit 10]
                               [--methods bind,llm_timing] [--model gpt-5.6]
                               [--thinking medium] [--carrier remotion|hyperframes|manim]
                               [--workers 4] [--root cases/e2e] [--timeout 3600] [--retries 1]

Each run gets its own case under <root>/<method>__[<carrier>__]<model>/<topic_id> and invokes
./ecovid.sh run ... --json. Progress is saved in <root>/manifest.json so interrupted runs resume.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.path.join(ROOT, "ecovid.sh")
lock = threading.Lock()

SOURCES = {"remotion": ("src", "Direct.tsx"), "hyperframes": ("index.html",), "manim": ("scene.py",)}


def is_real_video(case_dir: str) -> bool:
    try:
        carrier = json.load(open(os.path.join(case_dir, "case.json"), encoding="utf-8")).get("carrier", "remotion")
    except (OSError, json.JSONDecodeError):
        return False
    source = os.path.join(case_dir, *SOURCES.get(carrier, SOURCES["remotion"]))
    video = os.path.join(case_dir, "out", "video.mp4")
    return os.path.exists(video) and os.path.getsize(video) > 10_000 and os.path.exists(source) and os.path.getsize(source) > 1500


def load_manifest(path: str) -> dict:
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_manifest(path: str, data: dict) -> None:
    with lock:
        tmp = path + ".tmp"
        json.dump(data, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, path)


def run_one(job: dict, timeout: int, retries: int, manifest: dict, manifest_path: str) -> dict:
    key = job["key"]
    case_dir = job["case_dir"]
    for attempt in range(retries + 1):
        if os.path.exists(case_dir) and not is_real_video(case_dir):
            shutil.rmtree(case_dir)
        if not os.path.exists(case_dir):
            extra = ["--carrier", job["carrier"]] if job.get("carrier", "remotion") != "remotion" else []
            subprocess.run([RUN, "new", case_dir, "--topic", job["topic"], "--lang", job["lang"], "--id", job["id"], *extra],
                           check=True, capture_output=True, text=True)
        t0 = time.time()
        cmd = [RUN, "run", case_dir, "--mode", job["method"], "--model", job["model"],
               "--thinking", job["thinking"], "--json"]
        if job.get("brief"):
            cmd += ["--prompt", job["brief"]]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            status = "ok" if is_real_video(case_dir) else f"no_video(rc={proc.returncode})"
            err = proc.stderr[-600:]
        except subprocess.TimeoutExpired:
            status, err = "timeout", ""
        rec = {**job, "status": status, "attempt": attempt + 1, "seconds": round(time.time() - t0, 1), "stderr": err}
        manifest[key] = rec
        save_manifest(manifest_path, manifest)
        if status == "ok":
            return rec
    return manifest[key]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench", default=os.path.join(ROOT, "eval", "bench", "bench60.json"))
    ap.add_argument("--ids", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--methods", default="bind,llm_timing")
    ap.add_argument("--model", default=os.environ.get("OPENAI_MODEL", "gpt-5.6"))
    ap.add_argument("--thinking", default="medium")
    ap.add_argument("--carrier", default="remotion", choices=("remotion", "hyperframes", "manim"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--root", default=os.path.join(ROOT, "cases", "e2e"))
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--retries", type=int, default=1)
    a = ap.parse_args(argv)
    a.root = os.path.abspath(a.root)

    topics = json.load(open(a.bench, encoding="utf-8"))["topics"]
    if a.ids:
        wanted = set(a.ids.split(","))
        topics = [t for t in topics if t["id"] in wanted]
    if a.limit:
        topics = topics[: a.limit]
    os.makedirs(a.root, exist_ok=True)
    manifest_path = os.path.join(a.root, "manifest.json")
    manifest = load_manifest(manifest_path)

    model_slug = a.model.replace("/", "-")
    jobs = []
    for method in a.methods.split(","):
        for t in topics:
            group = f"{method}__{model_slug}" if a.carrier == "remotion" else f"{method}__{a.carrier}__{model_slug}"
            case_dir = os.path.join(a.root, group, t["id"])
            key = f"{group}/{t['id']}"
            if manifest.get(key, {}).get("status") == "ok" and is_real_video(case_dir):
                continue
            jobs.append({"key": key, "case_dir": case_dir, "method": method, "model": a.model, "thinking": a.thinking,
                         "carrier": a.carrier, "id": t["id"], "topic": t["title"], "lang": t["lang"], "brief": t.get("brief", "")})
    print(f"e2e: {len(jobs)} jobs to run ({len(manifest)} in manifest), workers={a.workers}", flush=True)
    if not jobs:
        return 0
    done = 0
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        futs = [pool.submit(run_one, j, a.timeout, a.retries, manifest, manifest_path) for j in jobs]
        for fut in as_completed(futs):
            rec = fut.result()
            done += 1
            print(f"[{done}/{len(jobs)}] {rec['key']}: {rec['status']} ({rec['seconds']}s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
