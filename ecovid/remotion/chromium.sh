#!/usr/bin/env bash
# Browser wrapper used as REMOTION_BROWSER_EXECUTABLE.
# Uses CHROME_BIN if set, otherwise the chrome-headless-shell downloaded by
# `npx remotion browser ensure` into node_modules/.remotion.
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bin="${CHROME_BIN:-}"
if [[ -z "$bin" ]]; then
  for c in "$here"/node_modules/.remotion/chrome-headless-shell/*/chrome-headless-shell-*/chrome-headless-shell; do
    [[ -x "$c" ]] && bin="$c" && break
  done
fi
if [[ -z "$bin" || ! -x "$bin" ]]; then
  echo "chromium.sh: no chrome-headless-shell found; run: ./ecovid.sh setup" >&2
  exit 127
fi
exec "$bin" --no-sandbox --disable-dev-shm-usage "$@"
