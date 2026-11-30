#!/usr/bin/env bash
# Evaluate every rendered case under a root with the 5-metric stack:
#   Def. (defect_rate.py), VS (visual_sync.py), Vis-Rel (visual_relevance.py),
#   KC (knowledge_coverage.py), and M-KC / AES (metrics.py).
#
#   eval/run_eval.sh <cases_root> [--bank eval/bench/kc_bank_bench60.json] [--resume] [--jobs 4]
#
# Reads OPENAI_API_KEY, OPENAI_BASE_URL, and EVAL_JUDGE_MODEL from ./.env.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

export REMOTION_BROWSER_EXECUTABLE="$ROOT/ecovid/remotion/chromium.sh"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  PY="$ROOT/.venv/bin/python"
else
  PY="python3"
fi

cases_root="${1:?usage: eval/run_eval.sh <cases_root> [--bank FILE] [--resume] [--jobs N]}"; shift
bank="$ROOT/eval/bench/kc_bank_bench60.json"; resume=0; jobs=4
while [[ $# -gt 0 ]]; do
  case "$1" in
    --bank) bank="$2"; shift 2 ;;
    --resume) resume=1; shift ;;
    --jobs) jobs="$2"; shift 2 ;;
    *) echo "unknown option $1" >&2; exit 1 ;;
  esac
done

eval_one() {
  local c="$1"
  [[ -f "$c/out/video.mp4" ]] || { echo "skip (no video): $c"; return 0; }
  if [[ "$resume" == 1 && -f "$c/eval/metrics.json" ]]; then echo "done: $c"; return 0; fi
  "$PY" "$ROOT/eval/defect_rate.py" "$c" --hz 15 \
    && "$PY" "$ROOT/eval/visual_sync.py" "$c" \
    && "$PY" "$ROOT/eval/visual_relevance.py" "$c" \
    && { [[ -f "$bank" ]] && "$PY" "$ROOT/eval/knowledge_coverage.py" "$c" --bank "$bank" || true; } \
    && "$PY" "$ROOT/eval/metrics.py" "$c" \
    && echo "ok: $c" || echo "FAILED: $c"
}
export -f eval_one
export ROOT PY bank resume

shopt -s nullglob
for f in "$cases_root"/case.json "$cases_root"/*/case.json "$cases_root"/*/*/case.json; do dirname "$f"; done | sort \
  | xargs -P "$jobs" -I{} bash -c 'eval_one "$@"' _ {}
