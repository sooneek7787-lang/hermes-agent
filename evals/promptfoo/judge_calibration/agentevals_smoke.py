#!/usr/bin/env python3
"""Wave34 agentevals smoke: one tool-use trajectory, judge -> LMStudio.

Metrics:
  - create_trajectory_match_evaluator (strict / unordered / subset) — deterministic.
  - create_trajectory_llm_as_judge with an OpenAI client pointed at LMStudio
    (openevals ModelClient path: response_format json_schema, name "score").

Run:
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    .venv-eval/bin/python evals/promptfoo/judge_calibration/agentevals_smoke.py

Notes:
  - LMStudio rejects response_format.json_schema with a "strict" key in some builds;
    if the judge call 400s, run with --strip-strict (adapter drops the key).
  - LLMStudio base url / model via LMSTUDIO_BASE_URL / EVAL_MODEL env.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

BASE_URL = os.environ.get("LMSTUDIO_BASE_URL", "http://127.0.0.1:9292/v1")
MODEL = os.environ.get("EVAL_MODEL", "qwen4-35b-basalt-v6-repair")

USER = "What is the weather in Paris, and what time is it in Tokyo right now? Summarize both."

REFERENCE = [
    {"role": "user", "content": USER},
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_w1",
                "type": "function",
                "function": {"name": "get_weather", "arguments": json.dumps({"city": "Paris"})},
            }
        ],
    },
    {"role": "tool", "tool_call_id": "call_w1", "content": '{"city": "Paris", "temp_c": 7, "conditions": "overcast"}'},
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_t1",
                "type": "function",
                "function": {"name": "get_time", "arguments": json.dumps({"timezone": "Asia/Tokyo"})},
            }
        ],
    },
    {"role": "tool", "tool_call_id": "call_t1", "content": '{"timezone": "Asia/Tokyo", "local_time": "2026-12-20T23:41:07+09:00"}'},
    {"role": "assistant", "content": "Paris: 7C, overcast. Tokyo: 23:41 (Dec 20)."},
]

# Actual: same goal, but the agent makes an extra unnecessary get_weather(London)
# call before the time lookup (extra step, correct final answer).
ACTUAL = [
    {"role": "user", "content": USER},
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_a1",
                "type": "function",
                "function": {"name": "get_weather", "arguments": json.dumps({"city": "Paris"})},
            }
        ],
    },
    {"role": "tool", "tool_call_id": "call_a1", "content": '{"city": "Paris", "temp_c": 7, "conditions": "overcast"}'},
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_a2",
                "type": "function",
                "function": {"name": "get_weather", "arguments": json.dumps({"city": "London"})},
            }
        ],
    },
    {"role": "tool", "tool_call_id": "call_a2", "content": '{"city": "London", "temp_c": 9, "conditions": "rain"}'},
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_a3",
                "type": "function",
                "function": {"name": "get_time", "arguments": json.dumps({"timezone": "Asia/Tokyo"})},
            }
        ],
    },
    {"role": "tool", "tool_call_id": "call_a3", "content": '{"timezone": "Asia/Tokyo", "local_time": "2026-12-20T23:41:07+09:00"}'},
    {"role": "assistant", "content": "Paris: 7C, overcast. Tokyo: 23:41 (Dec 20). (Bonus: London 9C, rain.)"},
]


class _StripStrictCompletions:
    """Drops response_format.json_schema['strict'] when LMStudio's validator rejects it."""

    def __init__(self, inner):
        self._inner = inner

    def create(self, **kwargs):
        rf = kwargs.get("response_format")
        if isinstance(rf, dict) and rf.get("type") == "json_schema":
            js = rf.get("json_schema")
            if isinstance(js, dict) and "strict" in js:
                js = {k: v for k, v in js.items() if k != "strict"}
                kwargs = {**kwargs, "response_format": {"type": "json_schema", "json_schema": js}}
        return self._inner.create(**kwargs)


class _StripStrictChat:
    def __init__(self, completions):
        self.completions = completions


class StripStrictClient:
    """Minimal ModelClient-shaped adapter: client.chat.completions.create(...) with strict dropped."""

    def __init__(self, inner):
        self.chat = _StripStrictChat(_StripStrictCompletions(inner.chat.completions))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strip-strict", action="store_true", help="always use the strict-stripping adapter")
    args = ap.parse_args()

    from openai import OpenAI
    from agentevals.trajectory import create_trajectory_llm_as_judge, create_trajectory_match_evaluator

    client = OpenAI(base_url=BASE_URL, api_key="***", timeout=180.0)

    results = {}

    # 1) Deterministic match evaluators.
    for mode in ("strict", "unordered", "subset", "superset"):
        ev = create_trajectory_match_evaluator(
            trajectory_match_mode=mode, tool_args_match_mode="exact"
        )
        out = ev(outputs=ACTUAL, reference_outputs=REFERENCE)
        results[f"match_{mode}"] = out if isinstance(out, (bool, int, float, str)) else str(out)

    # 2) LLM-as-judge trajectory accuracy -> LMStudio.
    judge_kwargs = dict(judge=client, model=MODEL, use_reasoning=True)
    try:
        judge_ev = create_trajectory_llm_as_judge(**judge_kwargs)
        out = judge_ev(outputs=ACTUAL, reference_outputs=REFERENCE)
        if isinstance(out, tuple):
            score, reasoning = out
        elif isinstance(out, dict):
            score = out.get("score")
            reasoning = out.get("reasoning") or out.get("comment")
        else:
            score, reasoning = out, None
        results["llm_judge"] = {"score": score, "reasoning": reasoning}
    except Exception as e:
        results["llm_judge_error"] = str(e)[:300]
        if args.strip_strict or "strict" in str(e).lower() or "400" in str(e):
            print("[retry with strict-stripping adapter]", flush=True)
            judge_ev = create_trajectory_llm_as_judge(
                judge=StripStrictClient(client), model=MODEL, use_reasoning=True
            )
            out = judge_ev(outputs=ACTUAL, reference_outputs=REFERENCE)
            if isinstance(out, tuple):
                score, reasoning = out
            elif isinstance(out, dict):
                score = out.get("score")
                reasoning = out.get("reasoning") or out.get("comment")
            else:
                score, reasoning = out, None
            results["llm_judge"] = {"score": score, "reasoning": reasoning, "via": "strip_strict_adapter"}

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "agentevals_smoke.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"model": MODEL, "base_url": BASE_URL, "results": results}, f, indent=2, ensure_ascii=False)
    print(json.dumps(results, indent=2, ensure_ascii=False)[:3000])
    print(f"\nwritten: {out_path}")


if __name__ == "__main__":
    main()