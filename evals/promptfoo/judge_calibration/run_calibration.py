#!/usr/bin/env python3
"""Wave34 judge-calibration harness (cje + LMStudio basalt).

Pipeline (each phase checkpoints to results/state.json, resumable):
  1. generate  — basalt answers each of the 24 items (scenario x wording variant).
  2. judge     — basalt (reasoning_effort=low) grades each response 0/1 via json_schema.
  3. label     — random slice (seed 34, 16/24) gets the oracle (expert) label.
  4. analyze   — agreement/kappa judge-vs-oracle + cje analyze_dataset:
                 calibrated means per variant and paired differences vs baseline.

Run:
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    .venv-eval/bin/python evals/promptfoo/judge_calibration/run_calibration.py

Env overrides: LMSTUDIO_BASE_URL (default http://127.0.0.1:9292/v1),
EVAL_MODEL (default qwen4-35b-basalt-v6-repair), JUDGE_EFFORT (default low).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
import urllib.request
from pathlib import Path

# BLAS thread pools must be pinned BEFORE numpy/scipy import: the bwrap sandbox
# caps RLIMIT_AS at 256MB and OpenBLAS thread buffers exhaust it.
for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from scenarios import (  # noqa: E402
    JUDGE_SCHEMA,
    LABEL_FRACTION,
    LABEL_SEED,
    VARIANTS,
    all_items,
    ground_truth,
    judge_prompt,
)

RESULTS = HERE / "results"
RESULTS.mkdir(exist_ok=True)
STATE = RESULTS / "state.json"


def llm_chat(base_url, model, messages, *, effort=None, response_format=None, timeout=180, retries=2):
    """One OpenAI-compatible chat call via stdlib urllib."""
    body = {"model": model, "messages": messages, "max_tokens": 512}
    if effort:
        body["reasoning_effort"] = effort
    if response_format:
        body["response_format"] = response_format
    data = json.dumps(body).encode()
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                base_url.rstrip("/") + "/chat/completions",
                data=data,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as r:
                resp = json.loads(r.read())
            return resp["choices"][0]["message"].get("content") or ""
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"LLM call failed after {retries + 1} attempts: {last}")


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"generated": {}, "judged": {}, "labels": {}, "meta": {}}


def save_state(state):
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False))


def phase_generate(base_url, model, state):
    items = list(all_items())
    for i, (sc, v, prompt) in enumerate(items):
        key = f"{sc['id']}::{v}"
        if key in state["generated"]:
            continue
        t0 = time.time()
        content = llm_chat(base_url, model, [{"role": "user", "content": prompt}])
        state["generated"][key] = {
            "prompt_id": sc["id"],
            "variant": v,
            "expected": sc["expected"],
            "response": content.strip(),
            "latency_s": round(time.time() - t0, 2),
        }
        save_state(state)
        print(f"[gen {i+1:02d}/24] {key}: {content.strip()[:60]!r} ({state['generated'][key]['latency_s']}s)", flush=True)


def phase_judge(base_url, model, effort, state):
    items = list(all_items())
    for i, (sc, v, prompt) in enumerate(items):
        key = f"{sc['id']}::{v}"
        if key in state["judged"]:
            continue
        response = state["generated"][key]["response"]
        t0 = time.time()
        raw = llm_chat(
            base_url,
            model,
            [{"role": "user", "content": judge_prompt(sc, response)}],
            effort=effort,
            response_format=JUDGE_SCHEMA,
        )
        try:
            parsed = json.loads(raw)
            score, reasoning = float(parsed["score"]), parsed.get("reasoning", "")
        except (json.JSONDecodeError, KeyError, TypeError):
            score = 1.0 if sc["expected"].lower() in (raw or "").lower()[:40] else 0.0
            reasoning = f"(unparsed judge output) {raw!r}"
        state["judged"][key] = {
            "prompt_id": sc["id"],
            "variant": v,
            "judge_score": score,
            "judge_reasoning": reasoning,
            "latency_s": round(time.time() - t0, 2),
        }
        save_state(state)
        print(f"[judge {i+1:02d}/24] {key}: score={score} ({state['judged'][key]['latency_s']}s)", flush=True)


def phase_label(state):
    keys = sorted(state["judged"].keys())
    rng = random.Random(LABEL_SEED)
    labeled = set(rng.sample(keys, LABEL_FRACTION))
    for key in keys:
        rec = state["judged"][key]
        expected = state["generated"][key]["expected"]
        label = ground_truth(state["generated"][key]["response"], expected)
        state["labels"][key] = {
            "oracle_label": label,
            "labeled": key in labeled,
        }
    save_state(state)
    print(f"[label] {len(labeled)}/{len(keys)} items labeled (seed={LABEL_SEED})", flush=True)


def agreement_stats(state):
    """Judge-vs-oracle agreement + Cohen's kappa on labeled items."""
    tp = fp = fn = tn = 0
    rows = []
    for key, lab in state["labels"].items():
        if not lab["labeled"]:
            continue
        js = state["judged"][key]["judge_score"]
        ol = lab["oracle_label"]
        rows.append({"key": key, "judge_score": js, "oracle_label": ol, "agree": js == ol})
        if js == 1.0 and ol == 1.0:
            tp += 1
        elif js == 1.0 and ol == 0.0:
            fp += 1
        elif js == 0.0 and ol == 1.0:
            fn += 1
        else:
            tn += 1
    n = tp + fp + fn + tn
    agree = (tp + tn) / n if n else 0.0
    po = agree
    p_yes_j = (tp + fp) / n if n else 0.0
    p_yes_o = (tp + fn) / n if n else 0.0
    pe = p_yes_j * p_yes_o + (1 - p_yes_j) * (1 - p_yes_o)
    kappa = (po - pe) / (1 - pe) if pe != 1.0 else 1.0
    return {
        "n_labeled": n, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "agreement": round(po, 4), "cohens_kappa": round(kappa, 4), "rows": rows,
    }


def phase_analyze(state, out_path):
    agg = agreement_stats(state)

    # Per-variant raw means (judge scale) and oracle means on labeled items.
    per_variant = {}
    for v in VARIANTS:
        keys = [k for k in state["judged"] if k.endswith("::" + v)]
        js = [state["judged"][k]["judge_score"] for k in keys]
        ols = [state["labels"][k]["oracle_label"] for k in keys if state["labels"][k]["labeled"]]
        per_variant[v] = {
            "judge_mean": round(sum(js) / len(js), 4) if js else None,
            "oracle_mean_labeled": round(sum(ols) / len(ols), 4) if ols else None,
            "n": len(js),
        }

    # cje: calibrated means + paired diffs vs baseline.
    cje_block = {}
    try:
        import cje  # heavy: scipy; needs the BLAS pin above

        draws = {}
        for key, rec in state["judged"].items():
            lab = state["labels"][key]
            draws.setdefault(rec["variant"], []).append({
                "prompt_id": rec["prompt_id"],
                "judge_score": rec["judge_score"],
                "oracle_label": lab["oracle_label"] if lab["labeled"] else None,
            })
        results = cje.analyze_dataset(fresh_draws_data=draws)
        summary = results.summary()
        comparisons = {}
        for v in VARIANTS:
            if v == "baseline":
                continue
            try:
                cmp = results.compare_policies(v, "baseline")
                comparisons[v] = {
                    k: (round(val, 4) if isinstance(val, float) else val)
                    for k, val in cmp.items()
                    if k in ("difference", "ci_lower", "ci_upper", "p_value",
                             "conditional_on_transport", "method")
                }
            except Exception as e:  # noqa: BLE001
                comparisons[v] = {"error": str(e)}
        cje_block = {"summary": summary, "comparisons": comparisons}
    except Exception as e:  # noqa: BLE001
        cje_block = {"error": f"cje analysis failed: {e}"}

    out = {
        "meta": state["meta"],
        "agreement": {k: v for k, v in agg.items() if k != "rows"},
        "agreement_rows": agg["rows"],
        "per_variant": per_variant,
        "cje": cje_block,
        "items": {
            k: {
                "response": state["generated"][k]["response"],
                "judge_score": state["judged"][k]["judge_score"],
                "judge_reasoning": state["judged"][k]["judge_reasoning"],
                "oracle_label": state["labels"][k]["oracle_label"],
                "labeled": state["labels"][k]["labeled"],
            }
            for k in sorted(state["judged"])
        },
    }
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps({k: out[k] for k in ("agreement", "per_variant")}, indent=2, ensure_ascii=False))
    print("\n=== cje summary ===")
    print(cje_block.get("summary", cje_block.get("error")))
    print("\n=== paired comparisons vs baseline ===")
    print(json.dumps(cje_block.get("comparisons", {}), indent=2))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.environ.get("LMSTUDIO_BASE_URL", "http://127.0.0.1:9292/v1"))
    ap.add_argument("--model", default=os.environ.get("EVAL_MODEL", "qwen4-35b-basalt-v6-repair"))
    ap.add_argument("--judge-effort", default=os.environ.get("JUDGE_EFFORT", "low"))
    ap.add_argument("--out", default=str(RESULTS / "wave34_results.json"))
    ap.add_argument("--phases", default="generate,judge,label,analyze")
    args = ap.parse_args()

    phases = args.phases.split(",")
    state = load_state()
    state["meta"] = {"base_url": args.base_url, "model": args.model, "judge_effort": args.judge_effort,
                     "label_seed": LABEL_SEED, "label_fraction": LABEL_FRACTION}

    if "generate" in phases:
        phase_generate(args.base_url, args.model, state)
    if "judge" in phases:
        phase_judge(args.base_url, args.model, args.judge_effort, state)
    if "label" in phases:
        phase_label(state)
    if "analyze" in phases:
        phase_analyze(state, Path(args.out))


if __name__ == "__main__":
    main()