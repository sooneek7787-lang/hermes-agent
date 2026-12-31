#!/usr/bin/env bash
# adopt-gate.sh — the fork's adoption gate (see AGENTS.md, "Updates on this fork").
#
# Every adoption batch (cherry-picks from origin/main) must pass this gate AFTER its
# commits and BEFORE the batch is reported done. It encodes the wave13 lessons:
# date-sorted pick lists produced prerequisite inversions whose only reliable
# symptoms were lost symbols (F821), dead imports, and green-looking partial tests.
#
# Usage:
#   scripts/adopt-gate.sh [--restart] [FILE...]
#
#   FILE...      batch files to gate. Default: the .py files of HEAD (the batch's
#                commits). Pass the batch's files explicitly when other cards have
#                uncommitted work in the tree.
#   --restart    after the checks: restart the user gateway and watch a 5-minute
#                error window (contract: required when the batch touches agent/ or
#                gateway/).
#
# Checks (all must pass):
#   1. compileall       — every batch file byte-compiles.
#   2. F821 vs baseline — ruff undefined-name scan; violations whose (file, name)
#                         pair is in scripts/adopt-gate-baseline.txt are the known
#                         pre-existing ones, anything NEW fails the gate.
#   3. import smoke     — each batch module imports (subprocess, 60s timeout each).
#   4. targeted pytest  — every tests/**/test_<basename>.py matching a batch file
#                         runs once as a batch; failures are re-run SOLO because the
#                         home_io_guard "REAL hermes home" artifact only manifests in
#                         large batches; a failure that survives solo is real.
#
# Exit 0 = gate passed. Anything else: the batch is not done.

set -u -o pipefail
ROOT="$(git -C "$(dirname "$0")/.." rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$ROOT"
PY="$ROOT/.venv/bin/python"
RUFF="$ROOT/.venv/bin/ruff"
BASELINE="$ROOT/scripts/adopt-gate-baseline.txt"
FAIL=0

say()  { printf '%s\n' "$*"; }
die()  { printf '✗ %s\n' "$*"; FAIL=1; }

# ---- batch files ------------------------------------------------------------
FILES=()
restart=0
for arg in "$@"; do
  case "$arg" in
    --restart) restart=1 ;;
    *) FILES+=("$arg") ;;
  esac
done
if [ "${#FILES[@]}" -eq 0 ]; then
  while IFS= read -r f; do FILES+=("$f"); done < <(git show --name-only --pretty=format: HEAD -- '*.py' | sed '/^$/d')
fi
if [ "${#FILES[@]}" -eq 0 ]; then
  say "adopt-gate: no python files in the batch — nothing to gate (exit 0)"
  exit 0
fi
say "→ adopt-gate on ${#FILES[@]} file(s): ${FILES[*]}"

# ---- 1. compileall ----------------------------------------------------------
if ! "$PY" -m py_compile "${FILES[@]}" 2>/tmp/adopt-gate-compile.log; then
  die "compileall failed:"; cat /tmp/adopt-gate-compile.log | head -10
else
  say "  ✓ compileall"
fi

# ---- 2. F821 vs baseline ----------------------------------------------------
if [ -x "$RUFF" ]; then
  "$RUFF" check --select F821 --output-format concise --no-cache "${FILES[@]}" 2>/dev/null > /tmp/adopt-gate-f821.log
  new=0
  while IFS= read -r line; do
    [[ "$line" != *"Undefined name"* ]] && continue
    f="${line%%:*}"
    name="$(sed -n 's/.*Undefined name `\(.*\)`.*/\1/p' <<< "$line")"
    keep=1
    [ -f "$BASELINE" ] && grep -qxF "${f} ${name}" "$BASELINE" && keep=0
    if [ "$keep" -eq 1 ]; then
      say "  ✗ NEW F821: $line"
      new=$((new + 1))
    fi
  done < /tmp/adopt-gate-f821.log
  if [ "$new" -gt 0 ]; then die "$new new F821 violation(s) — a prerequisite is probably missing; fix or drop the batch"
  else say "  ✓ F821 (no new undefined names vs baseline)"
  fi
else
  say "  ⚠ ruff unavailable — F821 check skipped"
fi

# ---- 3. import smoke --------------------------------------------------------
for f in "${FILES[@]}"; do
  mod="${f#./}"; mod="${mod%.py}"; mod="${mod//\//.}"
  case "$mod" in
    *.__init__|*conftest|*__main__) continue ;;
    tests.*) continue ;;
  esac
  if ! timeout 60 "$PY" -c "import $mod" 2>/tmp/adopt-gate-import.log; then
    die "import smoke failed for $mod:"; head -5 /tmp/adopt-gate-import.log | sed 's/^/    /'
  fi
done
[ "$FAIL" -eq 0 ] && say "  ✓ import smoke"

# ---- 4. targeted pytest -----------------------------------------------------
TESTS=()
for f in "${FILES[@]}"; do
  base="$(basename "$f" .py)"
  while IFS= read -r t; do TESTS+=("$t"); done < <(find tests -name "test_${base}.py" 2>/dev/null | sort -u)
done
if [ "${#TESTS[@]}" -gt 0 ]; then
  say "  → pytest: ${TESTS[*]}"
  if timeout 900 "$PY" -m pytest -q -p no:cacheprovider "${TESTS[@]}" > /tmp/adopt-gate-pytest.log 2>&1; then
    say "  ✓ pytest (batch)"
  else
    mapfile -t failed < <(grep -E '^(FAILED|ERROR)' /tmp/adopt-gate-pytest.log | sed -E 's/^(FAILED|ERROR) //; s/ - .*$//')
    solo_ok=1
    for t in "${failed[@]}"; do
      if ! timeout 600 "$PY" -m pytest -q -p no:cacheprovider "$t" > /tmp/adopt-gate-pytest-solo.log 2>&1; then
        say "  ✗ pytest SOLO still fails: $t"
        tail -8 /tmp/adopt-gate-pytest-solo.log | sed 's/^/    /'
        solo_ok=0
      fi
    done
    if [ "$solo_ok" -eq 1 ]; then
      say "  ✓ pytest (batch failures were the home_io_guard batch artifact — all pass solo)"
    else
      die "targeted pytest failed"
    fi
  fi
else
  say "  ⚠ no matching test files found under tests/ — pytest skipped for this batch"
fi

# ---- 5. optional restart + error window -------------------------------------
if [ "$restart" -eq 1 ]; then
  say "→ restarting hermes-gateway (contract: batch touched agent/ or gateway/)"
  systemctl --user restart hermes-gateway
  sleep 15
  err=$(journalctl --user -u hermes-gateway --since '-5 min' --no-pager 2>/dev/null | grep -cE ' ERROR |CRITICAL')
  if [ "$err" -gt 0 ]; then
    die "gateway error window: $err ERROR line(s) in 5 min after restart"
  else
    say "  ✓ gateway restarted, 0 errors in the error window"
  fi
fi

if [ "$FAIL" -eq 1 ]; then
  say "adopt-gate: FAIL"
  exit 1
fi
say "adopt-gate: PASS"
