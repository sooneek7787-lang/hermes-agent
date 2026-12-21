#!/usr/bin/env bash
# Hermes shell-hook wrapper: injection-guard warn layer (post_tool_call).
# Zazel-pixel/injection-guard (MIT) + Hermes adapter in this directory.
# Fail-open: no python found -> exit 0. Kill switch: CLAUDE_INJECTION_GUARD=off.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${INJECTION_GUARD_PYTHON:-}"
if [ -z "$PY" ]; then
  for cand in python3 /usr/bin/python3 "$HOME"/.hermes/tools/python-*/bin/python3; do
    if command -v "$cand" >/dev/null 2>&1; then PY="$cand"; break; fi
  done
fi
if [ -z "$PY" ]; then
  exit 0
fi
exec "$PY" "$HERE/injection-guard-adapter.py"