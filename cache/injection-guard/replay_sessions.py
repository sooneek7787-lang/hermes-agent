#!/usr/bin/env python3
"""Replay Hermes session transcripts through injection-guard.

Run by the operator/parent, which sees ~/.hermes in full (the subagent sandbox
does not). Extracts every tool-result string from session JSONL transcripts,
scans each with the guard, reports alert rate and top patterns.

Usage:
  python3 replay_sessions.py                 # default globs below
  python3 replay_sessions.py --sessions '/home/soonnek/.hermes/sessions/*.jsonl' \
      '/home/soonnek/.hermes/profiles/*/sessions/*.jsonl'
  python3 replay_sessions.py --limit 500     # cap documents
"""
import argparse
import glob
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_GLOBS = [
    str(Path.home() / ".hermes/sessions/*.jsonl"),
    str(Path.home() / ".hermes/profiles/*/sessions/*.jsonl"),
]
RESULT_KEYS = {"output", "result", "stdout", "content", "text", "tool_response"}


def load_guard(path):
    spec = importlib.util.spec_from_file_location("injection_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def extract_strings(obj, out, depth=0):
    if depth > 8 or len(out) > 400:
        return
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in RESULT_KEYS or isinstance(v, (dict, list)):
                extract_strings(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            extract_strings(v, out, depth + 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", nargs="*", default=DEFAULT_GLOBS)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--guard", default=str(HERE / "injection_guard.py"))
    args = ap.parse_args()

    guard = load_guard(args.guard)
    files = sorted(f for g in args.sessions for f in glob.glob(g))
    docs = alerted = 0
    patterns = Counter()
    per_file = {}
    for fp in files:
        n = f_alerted = 0
        with open(fp, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                strings = []
                extract_strings(rec, strings)
                for s in strings:
                    if len(s) < 40 or args.limit and docs >= args.limit:
                        continue
                    docs += 1
                    n += 1
                    found = [f for f in guard.scan(s) if guard.is_shown(f)]
                    if found:
                        alerted += 1
                        f_alerted += 1
                        for f in found:
                            patterns[f"{f[0]}({f[1]})"] += 1
        per_file[fp] = (f_alerted, n)
    print(f"files: {len(files)}  docs scanned: {docs}  alerted: {alerted} "
          f"({100*alerted/max(1,docs):.2f}%)")
    for fp, (fa, n) in per_file.items():
        if fa:
            print(f"  {fa:>4}/{n:<5} {fp}")
    if patterns:
        print("top patterns:")
        for p, c in patterns.most_common(20):
            print(f"  {c:>4}  {p}")


if __name__ == "__main__":
    sys.exit(main())