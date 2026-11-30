#!/usr/bin/env bash
# EcoVid agent harness CLI.
#
#   ./ecovid.sh setup                         install Node deps, headless Chrome, and Python venv
#   ./ecovid.sh new <case> --topic "..."      create a case [--lang en|zh] [--id b01]
#                                             [--carrier remotion|hyperframes|manim] [--theme obsidian-gold]
#   ./ecovid.sh run <case> [options]          run the agent [--mode bind|llm_timing] [--model MODEL]
#                                             [--thinking off|low|medium|high] [--context compact|full]
#                                             [--json] [-c|--continue] [--prompt "..."]
#   ./ecovid.sh check <case>                  run 8 Hz geometry probe + residual diagnostics
#   ./ecovid.sh render <case>                 render out/video.mp4
#   ./ecovid.sh sync <case>                   sync harness runtime files into a case
#   ./ecovid.sh test                          run TypeScript, pytest, compaction, and contract self-tests
#
# Configure OPENAI_API_KEY, OPENAI_BASE_URL, and OPENAI_MODEL in ./.env (see .env.example).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EC="$ROOT/ecovid"
CASES="$ROOT/cases"

if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

PI_CLI="$ROOT/pi/node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  PY="$ROOT/.venv/bin/python"
else
  PY="python3"
fi

export ECOVID_ROOT="$ROOT"
export ECOVID_PYTHON="$PY"
export REMOTION_BROWSER_EXECUTABLE="$EC/remotion/chromium.sh"
export PI_OFFLINE=1 PI_SKIP_VERSION_CHECK=1 PI_TELEMETRY=0

die() { echo "ecovid: $*" >&2; exit 1; }

carrier_of() {
  "$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("carrier","remotion"))' "$1/case.json" 2>/dev/null || echo remotion
}

case_dir() {
  local name="$1"
  case "$name" in
    /*) echo "$name" ;;
    */*) echo "$PWD/$name" ;;
    *) echo "$CASES/$name" ;;
  esac
}

new_case() {
  local name="" topic="" lang="en" id="" carrier="remotion" theme="obsidian-gold"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --topic) topic="$2"; shift 2 ;;
      --lang) lang="$2"; shift 2 ;;
      --id) id="$2"; shift 2 ;;
      --carrier) carrier="$2"; shift 2 ;;
      --theme) theme="$2"; shift 2 ;;
      -*) die "unknown option for new: $1" ;;
      *) name="$1"; shift ;;
    esac
  done
  [[ -n "$name" && -n "$topic" ]] || die "usage: new <case> --topic \"...\" [--lang en|zh] [--id b01] [--carrier remotion|hyperframes|manim] [--theme obsidian-gold]"
  (cd "$EC" && "$PY" -m core.themes list) | grep -qx "$theme" || die "unknown theme $theme (see ecovid/themes.json)"
  local dir; dir="$(case_dir "$name")"
  [[ -e "$dir" ]] && die "$dir already exists"
  mkdir -p "$(dirname "$dir")"
  case "$carrier" in
    remotion)
      cp -r "$EC/template" "$dir"
      rm -rf "$dir/node_modules"
      ln -s "$EC/remotion/node_modules" "$dir/node_modules" ;;
    hyperframes)
      cp -r "$ROOT/hyperframes/template" "$dir"
      node "$ROOT/hyperframes/harness/sync_assets.mjs" "$dir" ;;
    manim)
      cp -r "$ROOT/manim/template" "$dir"
      cp "$ROOT/manim/runtime_manim.py" "$dir/" ;;
    *) die "unknown carrier: $carrier" ;;
  esac
  mkdir -p "$dir/public" "$dir/logs" "$dir/out"
  [[ "$carrier" == remotion ]] && (cd "$EC" && "$PY" -m core.themes ts "$theme" "$dir/src/theme.ts")
  "$PY" - "$dir/case.json" "${id:-$(basename "$dir")}" "$topic" "$lang" "$theme" <<'PY'
import json, sys
path, cid, topic, lang, theme = sys.argv[1:6]
data = json.load(open(path, encoding="utf-8"))
data.update({"id": cid, "topic": topic, "lang": lang, "theme": theme})
json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
  echo "$dir"
}

themed_prompt() {
  local dir="$1" src="$2" theme
  theme="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("theme") or "obsidian-gold")' "$dir/case.json")"
  if [[ "$theme" == obsidian-gold ]]; then echo "$src"; return; fi
  (cd "$EC" && "$PY" -m core.themes prompt "$theme" "$src" "$dir/logs/system_prompt.md")
  echo "$dir/logs/system_prompt.md"
}

sync_runtime() {
  local dir; dir="$(case_dir "$1")"
  case "$(carrier_of "$dir")" in
    hyperframes) node "$ROOT/hyperframes/harness/sync_assets.mjs" "$dir"; return ;;
    manim) cp "$ROOT/manim/runtime_manim.py" "$dir/"; return ;;
  esac
  [[ -d "$dir/src" ]] || die "not a case: $dir"
  cp -r "$EC/template/src/runtime/." "$dir/src/runtime/"
  cp "$EC/template/src/Root.tsx" "$EC/template/src/index.ts" "$dir/src/"
  [[ -f "$dir/src/theme.ts" ]] || cp "$EC/template/src/theme.ts" "$dir/src/"
  cp "$EC/template/tsconfig.json" "$EC/template/remotion.config.ts" "$dir/"
  [[ -e "$dir/node_modules" ]] || ln -s "$EC/remotion/node_modules" "$dir/node_modules"
}

render_case() {
  local dir; dir="$(case_dir "$1")"; shift || true
  case "$(carrier_of "$dir")" in
    hyperframes) node "$ROOT/hyperframes/harness/render_hf.mjs" "$dir" "$@"; return ;;
    manim) "$PY" "$ROOT/manim/harness/render_manim.py" "$dir" "$@"; return ;;
  esac
  local extra=()
  grep -q "from ['\"]\./runtime/timeline['\"]" "$dir/src/Direct.tsx" 2>/dev/null && extra+=(--narration)
  node "$EC/remotion/render_direct.mjs" "$dir" "${extra[@]}" "$@"
}

check_case() {
  local dir; dir="$(case_dir "$1")"
  case "$(carrier_of "$dir")" in
    hyperframes) node "$ROOT/hyperframes/harness/check_hf.mjs" "$dir" --hz 8 ;;
    manim) "$PY" "$ROOT/manim/harness/probe_manim.py" "$dir" --hz 8 ;;
    *) node "$EC/remotion/check_direct.mjs" "$dir" --hz 8 --visual --narration ;;
  esac
  (cd "$EC" && "$PY" -m core.probe_report "$dir/logs/probe.json" --visual --json "$dir/logs/check_manual.json")
}

topic_prompt() {
  local dir="$1"
  "$PY" - "$dir/case.json" <<'PY'
import json, sys
c = json.load(open(sys.argv[1], encoding="utf-8"))
topic, lang = c.get("topic", ""), c.get("lang", "en")
if lang == "zh":
    print(f"主题简介：请制作一个独立完整、时长 45–60 秒的中文旁白讲解视频，主题是「{topic}」。视频需要介绍核心概念、解释其原理，并通过一个具体例子进行演示。")
else:
    print(f'Topic brief: create a self-contained 45-60 s narrated explainer video on "{topic}" that introduces the core concept, '
          "explains its mechanism, and walks through a concrete example. Narrate in English.")
PY
}

prepare_agent_home() {
  local dir="$1" model="$2" thinking="$3"
  local home="$dir/.cache/agent-home"
  mkdir -p "$home"
  cp "$EC/agent-home/settings.json" "$home/settings.json"
  "$PY" - "$EC/agent-home/models.json" "$home/models.json" "${OPENAI_BASE_URL:-https://api.openai.com/v1}" "$model" "$thinking" <<'PY'
import json, sys
src, dst, base_url, model_id, thinking = sys.argv[1:6]
cfg = json.load(open(src, encoding="utf-8"))
prov = cfg["providers"]["openai"]
prov["baseUrl"] = base_url.rstrip("/")
reasoning = thinking != "off"
prov["compat"]["supportsReasoningEffort"] = reasoning
prov["models"] = [{
    "id": model_id,
    "name": model_id,
    "reasoning": reasoning,
    "input": ["text", "image"],
    "contextWindow": 262144,
    "maxTokens": 32768,
}]
json.dump(cfg, open(dst, "w", encoding="utf-8"), indent=2)
PY
  echo "$home"
}

run_case() {
  local name="" mode="bind" model="${OPENAI_MODEL:-gpt-5.6}" thinking="medium"
  local context="" json=0 continue_flag=0 prompt=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --mode) mode="$2"; shift 2 ;;
      --model) model="$2"; shift 2 ;;
      --thinking) thinking="$2"; shift 2 ;;
      --context) context="$2"; shift 2 ;;
      --prompt) prompt="$2"; shift 2 ;;
      --json) json=1; shift ;;
      --continue|-c) continue_flag=1; shift ;;
      -*) die "unknown option for run: $1" ;;
      *) name="$1"; shift ;;
    esac
  done
  [[ -n "$name" ]] || die "usage: run <case> [options]"
  [[ -n "${OPENAI_API_KEY:-}" ]] || die "OPENAI_API_KEY is not set (configure ./.env; see .env.example)"
  local dir; dir="$(case_dir "$name")"
  [[ -f "$dir/case.json" ]] || die "not a case: $dir (create it with: ./ecovid.sh new <case> --topic ...)"
  case "$mode" in
    bind) context="${context:-compact}" ;;
    llm_timing) context="${context:-full}" ;;
    *) die "mode must be bind or llm_timing" ;;
  esac
  [[ -f "$PI_CLI" ]] || die "PiAgent CLI not found at $PI_CLI (run: ./ecovid.sh setup)"
  sync_runtime "$dir"
  mkdir -p "$dir/logs" "$dir/.sessions"
  local ts; ts="$(date +%Y%m%d_%H%M%S)"
  echo "ecovid mode=$mode context=$context model=$model thinking=$thinking started=$ts" | tee -a "$dir/logs/harness.txt"

  export ECOVID_MODE="$mode" ECOVID_CONTEXT="$context"
  export PI_CODING_AGENT_DIR="$(prepare_agent_home "$dir" "$model" "$thinking")"

  [[ -n "$prompt" ]] || prompt="$(topic_prompt "$dir")"
  local prompt_file="$EC/prompts/$mode.md"
  case "$(carrier_of "$dir")" in
    hyperframes) prompt_file="$ROOT/hyperframes/prompts/$mode.md" ;;
    manim) prompt_file="$ROOT/manim/prompts/$mode.md" ;;
  esac
  prompt_file="$(themed_prompt "$dir" "$prompt_file")"
  local args=(--provider openai --model "$model" --thinking "$thinking"
    -ne -e "$EC/extension/index.ts" --no-skills --no-mcp -np -nc --no-themes
    --append-system-prompt "$prompt_file" --session-dir "$dir/.sessions")
  [[ "$continue_flag" == 1 ]] && args+=(--continue)
  local tag="${ts}_${mode}_${model//\//-}"
  cd "$dir"
  if [[ "$json" == 1 ]]; then
    node "$PI_CLI" "${args[@]}" --mode json "$prompt" > "$dir/logs/$tag.jsonl"
  else
    node "$PI_CLI" "${args[@]}" -p "$prompt" | tee "$dir/logs/$tag.txt"
  fi
  [[ -f "$dir/out/video.mp4" ]] && echo "video: $dir/out/video.mp4"
}

setup() {
  command -v node >/dev/null || die "node >= 22 is required"
  (cd "$ROOT/pi" && npm install --no-audit --no-fund)
  (cd "$EC/remotion" && npm install --no-audit --no-fund)
  (cd "$ROOT/hyperframes" && npm install --no-audit --no-fund)
  (cd "$EC/remotion" && npx remotion browser ensure)
  [[ -e "$EC/template/node_modules" ]] || ln -s ../remotion/node_modules "$EC/template/node_modules"
  if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
    python3 -m venv "$ROOT/.venv"
    PY="$ROOT/.venv/bin/python"
  fi
  "$PY" -m pip install -q -r "$ROOT/requirements.txt" -r "$ROOT/manim/requirements.txt"
  echo "setup done (python: $PY)"
}

run_tests() {
  node "$EC/remotion/node_modules/typescript/bin/tsc" -p "$EC/extension/tsconfig.json"
  (cd "$EC" && "$PY" -m pytest -q tests)
  node "$EC/tests/compact_replay.mjs" --self-test
  node "$EC/tests/contract.mjs"
  if [[ -d "$ROOT/hyperframes/node_modules" ]]; then ECOVID_PYTHON="$PY" node "$ROOT/hyperframes/tests/probe_selftest.mjs"; fi
  if "$PY" -c "import manim" 2>/dev/null; then "$PY" "$ROOT/manim/tests/probe_selftest.py"; fi
}

cmd="${1:-}"; shift || true
case "$cmd" in
  setup) setup ;;
  new) new_case "$@" ;;
  run) run_case "$@" ;;
  check) check_case "$@" ;;
  render) render_case "$@" ;;
  sync) sync_runtime "$@" ;;
  test) run_tests ;;
  *) sed -n '2,15p' "$0"; exit 1 ;;
esac
