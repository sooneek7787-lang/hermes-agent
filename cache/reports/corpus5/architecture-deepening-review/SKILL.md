---
name: architecture-deepening-review
description: "Review a codebase for architecture deepening opportunities: shallow modules, weak seams, scattered domain logic, low testability, high coupling, and AI-navigability friction. Use when the user asks for architecture improvement, refactoring opportunities, modularity, test seams, or maintainability review."
license: MIT
metadata:
  abvx_status: experimental
  abvx_origin: adapted
---

# Architecture Deepening Review

Find refactors that increase leverage and locality. A deeper module hides meaningful behavior behind a smaller, clearer interface.

## Vocabulary

- Module: code with an interface and implementation.
- Interface: everything callers must know, including types, invariants, errors, ordering, config, and side effects.
- Seam: place where behavior can vary without editing callers.
- Adapter: concrete implementation behind a seam.
- Depth: useful behavior hidden behind a small interface.
- Locality: related behavior and knowledge concentrated in one place.

## Review Workflow

1. Read the nearest README, architecture docs, domain glossary, ADRs, and tests when present.
2. Map the user-facing or domain workflow before judging structure.
3. Look for friction:
   - understanding one concept requires bouncing across many files;
   - modules pass through data with little leverage;
   - tests exist only around extracted fragments, not real behavior;
   - domain rules are duplicated across callers;
   - adapters exist in theory but only one implementation exists;
   - hidden coupling crosses package or component boundaries;
   - naming does not match domain language.
4. Apply the deletion test: if removing a module only moves complexity into callers, it may be shallow. If removing it spreads domain complexity everywhere, it is probably earning its keep.
5. Rank candidates by payoff, risk, and confidence.

## Stack-redesign sequencing
When the ask covers an entire system (memory, retrieval, wiki, serving, agent), use this order before any benchmark or edit:
1. Write the target outcome in one sentence, then inventory what exists: components, authoritative paths, config owners, data flows, and local models/capabilities.
2. Read official docs and primary GitHub sources for how each component should work. Record repo/commit/license, exact file or command, compatibility limit, and the smallest viable adaptation.
3. Build one matrix: `what exists → what should exist → ready solution → minimal diff → done check`. Rank gaps only after the matrix is complete.
4. Benchmark only to decide between named alternatives; never open a whole-system redesign with micro-tests. Treat earlier measurements as inputs, not as the goal.
5. Slice implementation vertically after the matrix is accepted; each slice preserves behavior and has an end-to-end check.

Pitfalls:
- Do not lead a whole-system redesign with micro-benchmarks — they optimize the current architecture before the target architecture is known.
- Verify every subagent or caller path against the live authoritative paths before trusting findings — a fork with identical filenames produces confident false claims.
- Prefer a ready upstream solution with the smallest diff over a clean rewrite — a mature component carries behavior a rewrite silently drops.
- If the operator redirects to design-first, stop in-flight verification work immediately and mark its partial output as non-evidence.

## Candidate Format

For each candidate:

- files/modules;
- current friction;
- proposed deeper module or seam;
- expected locality and leverage gain;
- testability improvement;
- risks and migration path;
- recommendation strength: strong, worth exploring, or speculative.

Do not implement broad refactors without user confirmation. For implementation, carve one vertical slice and preserve behavior with tests.

## Optional HTML Report

When the user asks for a shareable architecture review, executive-readable report, or visual artifact, do not inline a long prose dump. Route the findings into `html-diagram-artifact` or `html-brief-artifact` after the candidate list is stable. The HTML artifact should stay evidence-backed: files/modules, friction, proposed seam, benefit, risk, and first slice.

## Final Report

End with the top recommendation, the smallest first step, and what evidence would change the recommendation.
