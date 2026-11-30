"""Independent 15 Hz layout probe and Static Frame Defect Rate (Def.).

usage: python eval/defect_rate.py <case_dir> [--hz 15] [--min-rest 0.5]

Probes the full element tree of the rendered program at --hz, finds stationary
rest intervals lasting at least --min-rest seconds without any box movement,
and reports the share of rest frames with a text overlap, shape occlusion or
canvas overflow:  Def. = |{t in R : D_spatial(G_t) > 0}| / |R|.
Writes <case>/eval/probe15.json and <case>/eval/def.json.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ECOVID, ROOT, case_paths, load_json, save_json  # noqa: E402
from core.geometry import static_defect_rate  # noqa: E402


def run_mode(case_dir: str) -> str:
    try:
        lines = open(os.path.join(case_dir, "logs", "harness.txt"), encoding="utf-8").read().strip().splitlines()
    except OSError:
        return "bind"
    return "llm_timing" if lines and "mode=llm_timing" in lines[-1] else "bind"


def probe_command(case_dir: str, hz: float, out: str) -> list[str]:
    carrier = (load_json(os.path.join(case_dir, "case.json"), {}) or {}).get("carrier", "remotion")
    if carrier == "hyperframes":
        script = os.path.join(ROOT, "hyperframes", "harness", "check_hf.mjs")
        args = ["node", script, case_dir, "--hz", str(hz), "--out", out]
        if run_mode(case_dir) == "llm_timing":
            args.append("--manual")
    elif carrier == "manim":
        script = os.path.join(ROOT, "manim", "harness", "probe_manim.py")
        args = [sys.executable, script, case_dir, "--hz", str(hz), "--out", out]
    else:
        script = os.path.join(ECOVID, "remotion", "check_direct.mjs")
        args = ["node", script, case_dir, "--hz", str(hz), "--visual", "--out", out]
        if "./runtime/timeline" in open(os.path.join(case_dir, "src", "Direct.tsx"), encoding="utf-8").read():
            args.append("--narration")
    if not os.path.exists(script):
        raise SystemExit(f"carrier {carrier} is not available in this checkout ({script} missing)")
    return args


def probe(case_dir: str, hz: float) -> dict:
    case_dir = os.path.abspath(case_dir)
    paths = case_paths(case_dir)
    args = probe_command(case_dir, hz, paths["probe"])
    r = subprocess.run(args, capture_output=True, text=True, timeout=1800)
    res = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {"ok": False, "error": r.stderr[-800:]}
    if not res.get("ok"):
        raise RuntimeError(f"probe failed for {case_dir}: {res.get('error')}")
    return load_json(paths["probe"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case_dir")
    ap.add_argument("--hz", type=float, default=15.0)
    ap.add_argument("--min-rest", type=float, default=0.5)
    ap.add_argument("--reuse", action="store_true", help="reuse an existing eval/probe15.json")
    a = ap.parse_args(argv)
    paths = case_paths(a.case_dir)
    data = load_json(paths["probe"]) if a.reuse else None
    if not data:
        data = probe(a.case_dir, a.hz)
    rate, bad, rest = static_defect_rate(data["frames"], a.min_rest)
    out = {"def": rate, "rest_frames": rest, "defect_frames": bad, "frames": len(data["frames"]), "hz": data.get("hz")}
    save_json(os.path.join(paths["eval"], "def.json"), out)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
