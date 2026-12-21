---
name: rag-retrieval-calibration
description: "Decide RAG verdicts; calibrate threshold & coverage live. Use when deciding RAG verdicts; calibrate threshold and coverage live."
version: 1.0.0
category: mlops
metadata:
  hermes:
    tags: [rag, reranker, thresholds, calibration, coverage, retrieval]
---

# Rag Retrieval Quality & Verdict Calibration

Class of work: from an RAG pull, take the DECISION, not just show similar fragments —
"material exists / it is a gap / answer". Two jobs: (1) decide by a calibrated metric, (2)
make the retrieval layer surface real gaps via a coverage signal.

## Verdict: cross-encoder score, not vector distance
- Cross-encoder (reranker) reads query+document as a pair; bi-encoder distance is a coarse
  topic-proximity guess. Separating power differs: reranker score ~1.2–5.7 for "has answer",
  −4.5…−8.2 for "gap" (~5.8-pt margin, near-disjoint); vector distance 0.34–0.54 vs 0.73–1.08
  (~0.19, overlapping). On the same query they surface different leaders — that is expected;
  the metric that splits the clusters is what matters.
- Fallback: when reranker unavailable (stderr `WARN: reranker unavailable`), decide by distance —
  emergency path, flag it in the report as degraded, not as equal choice.
- Cross-encoder likes index pages/aggregators: ranks a page full of links higher than the
  substantive page. Yield TWO pointers — top scorer AND best substantive page (exclude
  directory/aggregate files).

## Calibration and benchmark workflow
- Before changing ranking, abstention, or index behavior, run the repository's existing labeled eval harness and retain its full output (overall metrics, per-case hit rank, expected file, and abstention results). Use the same query set and active index/config for every before/after comparison; report the observed numbers, not old memory or a previous run.
- Audit every miss against its expected target before changing ranking: distinguish a retrieval failure from a stale or overly narrow label. Keep label corrections explicit and do not silently optimize the benchmark to the observed top result.
- Separate retrieval metrics (hit@k/MRR) from abstention safety (false retrievals); success in one is not evidence for the other. A passing doctor/canary verifies runtime plumbing, not ranking quality.
- For new capability searches in the RAG/Obsidian workflow, check the installable-skill ecosystem (`skills.sh` leaderboard, then `npx skills find` for targeted terms) as well as GitHub repositories; inspect the candidate source and tests before recommending or adapting it.

## Calibration: live questions, not guessed numbers
- Build two clusters: 3+ where material definitely exists, 3+ where it is foreign (different
  domain, no shared words with canon). One question proves nothing; see both together.
- Take the MAX "has-answer" and MIN "gap" on BOTH metrics; set threshold between them. Round
  number for reranker (clusters straddle 0). Write both extremes as a comment next to the
  constant so a future session sees calibration, not an arbitrary number.
- Re-calibrate after FULL re-index: chunk composition changes, old numbers stop describing the
  distribution.
- Separate the deciding function from side effects: `decide(hits)` returns verdict + reason,
  writes nothing;  registry write happens separately on a "gap verdict" — so calibration/tests run without
 noise in target files.

## Coverage signal (retrieval-layer fix)
- Replace binary term-count with a case-normalised coverage signal: breadth (fraction of query
  terms present) + depth (term density vs text length). Coverage is SUBTRACTED in both branches,
  so substantive content ranks lower (better).
- Orientation pitfall: distance branch does `d - W*coverage`; score branch must do
  `-float(s) - W*coverage` (adding coverage penalises substantive pages). Catch case-inconsistent
  matching (`t in text` vs `text.lower().count(t)`); normalise once with `lower = text.lower()`.
- Empty-query fallback: coverage 0 → pure semantic, crash-proof.

## Coverage signal (retrieval-layer fix)
- Replace binary term-count with a case-normalised coverage signal: breadth (fraction of query
  terms present) + depth (term density vs text length). Coverage is SUBTRACTED in both branches
  so substantive content ranks lower (better).
- Orientation pitfall: distance branch does `d - W*coverage`; score branch must do
  `-float(s) - W*coverage` (adding coverage penalises substantive pages). Catch case-inconsistent
  matching (`t in text` vs `text.lower().count(t)`); normalise once with `lower = text.lower()`.
- Empty-query fallback: coverage 0 → pure semantic, crash-proof.

## Pitfalls
- Rerank/OpenAI-compat returns `relevance_score`; native model-server returns `score` — read both
  (all-zero scores is the silent failure).
- LAN queries routed to WAN look like service refusals; proxies={"http": None, "https": None}
  on LAN queries.
- Don't "tune" threshold by one new question — drift; re-check the whole set.
