#!/usr/bin/env python3
"""Wave-34 A/B compare: baseline vs lever run(s).

Usage: python3 compare_w34.py <baseline.json> <variant.json> [variant2.json ...]
JSON = rag-eval output (full or --partial snapshot). Prints aggregates + per-case deltas.
"""
import json
import sys


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def agg(d):
    return {
        "n": d.get("n"), "n_total": d.get("n_total"),
        "mrr": d.get("mrr"), "hit@1": d.get("hit@1"),
        "hit@3": d.get("hit@3"), "hit@5": d.get("hit@5"),
        "abstain_total": (d.get("abstention") or {}).get("total"),
        "abstain_refused": (d.get("abstention") or {}).get("refused"),
        "false_retrieval_rate": (d.get("abstention") or {}).get("false_retrieval_rate"),
    }


def by_query(d):
    out = {}
    for c in d.get("cases", []):
        q = c.get("query") or c.get("q")  # rag-eval shape vs reconstructed shape
        out[q] = c
    return out


def rank_of(c):
    """hit_rank; abstain-кейсы: refused=0 (отказ), answered=None."""
    if c.get("category") == "abstain" or ("cat" in c and c.get("cat") == "abstain"):
        refused = c.get("abstain_refused")
        if refused is None:  # reconstructed shape: hit_rank=0 ⇒ refused
            return 0 if c.get("hit_rank") == 0 else None
        return 0 if refused else None
    return c.get("hit_rank")


def main():
    paths = sys.argv[1:]
    base = load(paths[0])
    bq = by_query(base)
    print(f"BASELINE: {paths[0]}")
    print(json.dumps(agg(base), ensure_ascii=False, indent=1))
    for p in paths[1:]:
        v = load(p)
        vq = by_query(v)
        print(f"\nVARIANT: {p}")
        print(json.dumps(agg(v), ensure_ascii=False, indent=1))
        better, worse, same = [], [], []
        for q, bc in bq.items():
            vc = vq.get(q)
            if vc is None:
                continue
            br, vr = rank_of(bc), rank_of(vc)
            is_abstain = bc.get("category") == "abstain" or bc.get("cat") == "abstain"
            if is_abstain:
                if br == vr:
                    continue
                # br/vr: 0 = refused (хорошо), None = answered (false retrieval)
                if br is not None and vr is None:
                    worse.append((q, f"abstain {br}->{vr} (refused→answered)"))
                elif br is None and vr is not None:
                    better.append((q, f"abstain {br}->{vr} (answered→refused)"))
                else:
                    (better if vr < br else worse).append((q, f"abstain {br}->{vr}"))
                continue
            if (br or 99) == (vr or 99):
                same.append(q)
            elif vr is not None and (br is None or vr < br):
                better.append((q, f"rank {br}->{vr}"))
            else:
                worse.append((q, f"rank {br}->{vr}"))
        print(f"per-case: better={len(better)} worse={len(worse)} same={len(same)}")
        for q, note in better:
            print(f"  BETTER  {note}  | {q[:70]}")
        for q, note in worse:
            print(f"  WORSE   {note}  | {q[:70]}")
        # abstain flips
        for q, bc in bq.items():
            vc = vq.get(q)
            if vc is None or bc.get("category") != "abstain":
                continue
            if bool(bc.get("abstain_refused")) != bool(vc.get("abstain_refused")):
                print(f"  ABSTAIN-FLIP  {q[:70]}: refused {bc.get('abstain_refused')}->{vc.get('abstain_refused')}")


if __name__ == "__main__":
    main()