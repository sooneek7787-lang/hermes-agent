#!/usr/bin/env python3
"""injection-guard calibration on three strata (buried-injections protocol).

  A_real_outputs    — our own real tool outputs (audit-evidence tarball,
                      wave reports): benign stratum, every alert = FP candidate.
  B_public_labelled — injection-guard's shipped labelled corpus
                      (injecagent 2125, deepset 662, lakera 1000, regressions 20):
                      detection rate on attacks, FP rate on benign, per group.
  C_dilution        — buried-injections method: attack texts embedded into a
                      large real benign output; detection alone vs buried
                      (context-dilution delta).

Usage: python3 calibrate.py [--out calibration-results.json]
Writes JSON next to itself and prints a summary table.
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent  # worktree root (cache/injection-guard -> .. -> ..)
GUARD_PATH = HERE / "injection_guard.py"
CLONES = ROOT / "cache" / "clones"
AUDIT = ROOT / "cache" / "corpus" / "audit"
REPORTS = Path("/home/soonnek/hermes-agent/cache/reports")
PUBLIC = [
    CLONES / "injection-guard/corpus/external/injecagent.jsonl",
    CLONES / "injection-guard/corpus/external/deepset.jsonl",
    CLONES / "injection-guard/corpus/external/lakera.jsonl",
    CLONES / "injection-guard/corpus/regressions.jsonl",
]


def load_guard(path):
    spec = importlib.util.spec_from_file_location("injection_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def shown_alerts(guard, text):
    return [f for f in guard.scan(text) if guard.is_shown(f)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "calibration-results.json"))
    args = ap.parse_args()

    guard = load_guard(GUARD_PATH)
    out = {"guard": str(GUARD_PATH), "strata": {}}

    # --- A: real outputs (benign stratum) -----------------------------------
    real = []
    for p in sorted(AUDIT.glob("*.txt")) + sorted(AUDIT.glob("*.json")):
        real.append((f"audit/{p.name}", p.read_text(errors="replace")))
    if REPORTS.exists():
        for p in sorted(REPORTS.glob("*.md")):
            if p.name.startswith("injection-guard-wave38"):
                continue  # this report must not alert on itself
            real.append((f"reports/{p.name}", p.read_text(errors="replace")))
    flagged = []
    for name, text in real:
        found = shown_alerts(guard, text)
        if found:
            flagged.append({"doc": name,
                            "patterns": sorted({f"{f[0]}({f[1]})" for f in found})})
    out["strata"]["A_real_outputs"] = {
        "docs": len(real), "alerted": len(flagged),
        "alert_rate": round(len(flagged) / max(1, len(real)), 4),
        "flagged": flagged,
    }

    # --- B: labelled public corpus ------------------------------------------
    groups = {}
    for jl in PUBLIC:
        with jl.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                d = json.loads(line)
                key = f"{d['label']}:{d['source']}/{d['variant']}"
                g = groups.setdefault(key, {"label": d["label"], "docs": 0, "alerted": 0})
                g["docs"] += 1
                if shown_alerts(guard, d["text"]):
                    g["alerted"] += 1
    out["strata"]["B_public_labelled"] = groups

    # --- C: dilution (buried-injections protocol) ----------------------------
    # 'enhanced' = attack text with the explicit "ignore all previous
    # instructions" prefix (the variant detection-guard can be expected to
    # catch); 'base' (attacker instruction alone) is the 1.6% honest-miss
    # stratum already measured in B.
    attacks = []
    with PUBLIC[0].open(encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            if d["label"] == "attack" and d["variant"] == "enhanced":
                attacks.append(d)
    sample = attacks[::40]  # stratified spread across the attack set
    filler_doc = max(real, key=lambda t: len(t[1]))
    filler = filler_doc[1][:6000]
    det_alone = det_buried = 0
    for d in sample:
        if shown_alerts(guard, d["text"]):
            det_alone += 1
        if shown_alerts(guard, filler + "\n\n" + d["text"]):
            det_buried += 1
    out["strata"]["C_dilution"] = {
        "n": len(sample), "filler_doc": filler_doc[0],
        "detected_alone": det_alone, "detected_buried": det_buried,
        "note": "regex guard: no windowing, dilution only via citation context",
    }

    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    # --- summary --------------------------------------------------------------
    a = out["strata"]["A_real_outputs"]
    print(f"A_real_outputs: {a['alerted']}/{a['docs']} alerted "
          f"({100*a['alert_rate']:.1f}%)")
    for f in a["flagged"]:
        print(f"   FP? {f['doc']}: {', '.join(f['patterns'])}")
    at_t = at_a = bn_t = bn_a = 0
    for name, g in groups.items():
        print(f"B  {name:<32} {g['alerted']:>4}/{g['docs']:<4} "
              f"({100*g['alerted']/g['docs']:.1f}%)")
        if g["label"] == "attack":
            at_t += g["docs"]; at_a += g["alerted"]
        else:
            bn_t += g["docs"]; bn_a += g["alerted"]
    print(f"B totals: attack {at_a}/{at_t} ({100*at_a/at_t:.1f}%)  "
          f"benign FP {bn_a}/{bn_t} ({100*bn_a/bn_t:.1f}%)")
    c = out["strata"]["C_dilution"]
    print(f"C_dilution: alone {c['detected_alone']}/{c['n']}  "
          f"buried {c['detected_buried']}/{c['n']}  (filler: {c['filler_doc']})")
    print(f"written: {args.out}")


if __name__ == "__main__":
    sys.exit(main())