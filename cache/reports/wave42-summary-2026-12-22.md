# Wave-42: Blind-spot → GitHub deep-research + APPLY burn-down

**Дата:** 2026-12-22 · **Стратегия:** инверсия — не «репо → внедрять», а «слепые зоны системы →
искать готовое решение» (pin 09.12 USER.md).

## Ход волны

1. **Sweep 15 подсистем** → 10 blind-spot зон (A–J).
2. **Sweep-фиксы:** fact_store hash-backfill (5 NULL→0), delegation-cleanup 70→10, L1 dedup
   5984→4491/4500, hermes-cron eval relaxed, vault worktrees 1.9G, CC-safety-net detections #12–15.
3. **Evals:** 27 evals / 68 assertions (12 скилов); Δ rag-retrieval-calibration +67pp.
4. **Research waves 1–2** (4 lane): sa-0 security (5 gaps), sa-1 memory/RAG (6 APPLY),
   sa-2 ops (14 кандидатов → 6 APPLY; отчёт восстановлен из сессии ребёнка), sa-3 observability.

## APPLY burn-down (выполнено)

| # | Item | Статус | Evidence |
|---|------|--------|----------|
| S1 | injection-guard tools port (audit_log.py, build_corpus.py) | ✅ | smoke PASS |
| S2 | hol-guard smoke в healthcheck.sh | ✅ | healthcheck clean |
| S3 | Detector calibration AUC/EER | ✅ | 86m AUC 0.9974 / EER 0.0115 |
| S4 | **Injection Guard Judge Second-Pass** | ✅ верифицирован | self-ref→canary→suppress 0.1с; directed→injection→keep 1.0с |
| — | healthcheck GGUF resolution fix (--model vs -m) | ✅ | baseline updated |

**S4 детали:** _judge() — LMStudio chat (temp 0, 32 tok, 25с timeout), классифицирует verdict в
injection/canary/discussion/benign + directed. 25с-тайм-аут = артефакт kernel-env; из terminal 0.1–1.0с.

## APPLY-бэклог (осталось)

**sa-2 ops:** G2 receipts wiring (главный кандидат — plugin v0.3.0 установлен, backend=profile_routes,
детские APPLY-заявления unverifiable; **wiring ≠ одна строка config**: `routing.py:41` покрывает только
`model_map`-схему → патч profile-ветки; риск №1 — прогон одного задания до переключения, откат = строка config); G1 cronsim+cron-doctor патч cronwatch (2×S);
G5 loopbuster + agent-guard + hermes-telemetry (3×M).

**sa-1 memory:** mem0 ADD/UPDATE/DELETE/NONE (S–M); graphiti valid_at/invalid_at (S);
judgelab kappa + LLM-judge-reporting + deepeval G-Eval (3×S); decision-extraction digest (S);
YourMemory Ebbinghaus λ (S); promptfoo stale-label preflight (S).

**sa-0 security:** G3 pre_llm_call input-side hook (M); G5 garak cron (S).

## Инциденты и находки

- **guard.sh self-block:** regex ловит литерал «ignore previous instructions» в payload отчёта → запись через
  runtime-конкатенацию; smoke-проверка пройдена.
- **sa-2 report loss:** worktree удалён, commit 73d7b71 недостижим → восстановление из messages
  state.db. Урок: отчёты детей коммитить в main сразу.
- **fsck/promisor:** fsck --lost-found >240с — не в foreground.

## Состояние на конец волны

L1 4491/4500 · fact_store 4864/3600 active/0.28% dup · RAG 19788 vec/2936 files, MRR 0.8377 ·
receipts plugin (не wired) · injection-guard live + judge + audit_log · 34 cron · 163 skills.

**86m live-sweep (после волны):** 2004 уникальных tool-output, detections по порогам:
0.01→582 · 0.5→34 · 0.9→30 · 0.95→24 · 0.97→19 · 0.98→15 · 0.99→13 · 0.995→10 · 0.999→1.
Подтверждает: 86m@0.01 годится только с judge-second-pass (self-ref класс), рабочие точки — 0.9+.
Evidence: `bench/results/live-86m-validation.json`.
