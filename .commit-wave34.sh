#!/bin/bash
# wave34 commit via git plumbing (git add dies under RLIMIT_AS=256MB: ~150 pack idxs mmap'd at startup).
set -euo pipefail
W=/home/soonnek/hermes-agent/.worktrees/subagent-sa-0-304dd525
cd "$W"
HEAD_SHA=$(git rev-parse HEAD)
BRANCH="hermes-subagent/subagent-sa-0-304dd525"

ho() { git hash-object -w "$1"; }
mt() { sort -t$'\t' -k2 | git mktree; }   # mktree wants name-sorted entries

# --- blobs ---
B_GITIGNORE=$(ho .gitignore)
B_PF_CONFIG=$(ho evals/promptfoo/promptfooconfig.yaml)
B_PF_PROTO=$(ho evals/promptfoo/promptfoo-judge-proto.yaml)
B_PF_PKG=$(ho evals/promptfoo/package.json)
B_SCEN=$(ho evals/promptfoo/judge_calibration/scenarios.py)
B_RUN=$(ho evals/promptfoo/judge_calibration/run_calibration.py)
B_SMOKE=$(ho evals/promptfoo/judge_calibration/agentevals_smoke.py)
B_STATE=$(ho evals/promptfoo/judge_calibration/results/state.json)
B_RES=$(ho evals/promptfoo/judge_calibration/results/wave34_results.json)
B_AGRES=$(ho evals/promptfoo/judge_calibration/results/agentevals_smoke.json)
B_REPORT=$(ho cache/reports/eval-calibration-wave34-2026-12-20.md)

# --- trees (bottom-up) ---
T_RESULTS=$(printf '100644 blob %s\tstate.json\n100644 blob %s\twave34_results.json\n100644 blob %s\tagentevals_smoke.json\n' "$B_STATE" "$B_RES" "$B_AGRES" | mt)
T_JC=$(printf '100644 blob %s\tragentevals_smoke.py\n100644 blob %s\tscenarios.py\n040000 tree %s\tresults\n100644 blob %s\trun_calibration.py\n' "$B_SMOKE" "$B_SCEN" "$T_RESULTS" "$B_RUN" | mt)
T_PF=$(printf '100644 blob %s\tpackage.json\n040000 tree %s\tjudge_calibration\n100644 blob %s\tpromptfoo-judge-proto.yaml\n100644 blob %s\tpromptfooconfig.yaml\n' "$B_PF_PKG" "$T_JC" "$B_PF_PROTO" "$B_PF_CONFIG" | mt)
T_REPORTS=$(printf '100644 blob %s\teval-calibration-wave34-2026-12-20.md\n' "$B_REPORT" | mt)
T_CACHE=$(printf '040000 tree %s\treports\n' "$T_REPORTS" | mt)

# evals: existing 83 entries + promptfoo
EVALS_HEAD=$(git ls-tree HEAD evals | awk '{print $3}')
T_EVALS=$( { git ls-tree "$EVALS_HEAD"; printf '040000 tree %s\tpromptfoo\n' "$T_PF"; } | mt)

# root: HEAD entries with evals replaced + cache added
T_ROOT=$( { git ls-tree HEAD | grep -v -P '\tevals$'; printf '040000 tree %s\tevals\n040000 tree %s\tcache\n' "$T_EVALS" "$T_CACHE"; } | mt)

echo "root tree: $T_ROOT"
COMMIT=$(printf 'wave34: judge-calibration harness (cje + agentevals) + promptfooconfig model fix\n\n- evals/promptfoo/judge_calibration/: scenarios.py (24 items = 6 scenarios x 4\n  wording variants), run_calibration.py (generate/judge/label/analyze, resumable\n  checkpoints), agentevals_smoke.py; results/*.json\n- cje: agreement 16/16 (kappa 1.0), paired-diff vs baseline via analyze_dataset\n- agentevals: match strict/unordered/subset/superset + llm-judge via LMStudio\n- promptfooconfig.yaml: xs-pro-mtp -> qwen4-35b-basalt-v6-repair (stale, verified\n  against /v1/models)\n- cache/reports/eval-calibration-wave34-2026-12-20.md (force-added, cache/ is gitignored)\n- .gitignore: .venv-eval/ .wheels/ .pip-cache/ .uv-cache/ .ptmp/\n' | git commit-tree "$T_ROOT" -p "$HEAD_SHA")
echo "commit: $COMMIT"
git update-ref "refs/heads/$BRANCH" "$COMMIT"
echo "updated refs/heads/$BRANCH"
git log --oneline -2 "$BRANCH" 2>/dev/null || git cat-file -t "$COMMIT"