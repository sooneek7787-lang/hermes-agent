# Wave-43 APPLY burn-down — part 2 (2026-12-22)

## G1 — cronwatch stale-детект (healthchecks cronsim-идея + cron-doctor checkStaleCrons)

Патч `~/.hermes/scripts/cronwatch.py` (+46 строк, additive-блок перед heartbeat dead-man):

1. **MISSED-STALE** (healthchecks `hc/api/models.py:312`, BSD-3): джоб со schedule.kind=cron,
   у которого published `next_run_at` в прошлом > `HERMES_CRONWATCH_STALE_OVERDUE_MIN` (30)
   и `last_run_at` старше next_run_at — диспетчер не продвинул расписание (silent stall).
   cronsim-зависимость НЕ нужна: Hermes сам публикует next_run_at в jobs.json —
   вычисление по cronsim было бы дублированием.
2. **STALE-NEVER-RUN** (cron-doctor `check.go:744` «no state after N days», MIT):
   enabled, repeat.completed==0, last_run_at=None, created > `HERMES_CRONWATCH_STALE_NEVER_RUN_DAYS` (7).

Selfish-фильтр (cronwatch/escalat) наследует существующий. Env-ручки для tuning/отката.

## Верификация
- py_compile OK; live jobs.json (34 джоба): CRONWATCH OK — 0 ложных срабатываний.
- Синтетика (fake jobs.json через HERMES_JOBS_JSON):
  - overdue 90m → `MISSED-STALE(job 'synthetic-stale-job' ... overdue 90m > 30m ...)` FIRED;
  - created 10d, completed=0 → `STALE-NEVER-RUN(job 'synthetic-never-run' ...)` FIRED;
  - reconcile-verbs подхватили synthetic-джобы (ESCALATE после 2 attempts) — интеграция целая.

## G2 — receipts wiring (part 1, повтор)
- profile_routes mirror в routing.py + provider wiring; 96 тестов; backend=receipts.
- Probe #1 (PONG): receipt_present=false — артефакт probe-дизайна (контракт «ровно одно слово»
  отключил receipt-блок) + документированный gap «hook payload carries no child cwd»
  (__init__.py:130) → _declined_root_verdict. Probe #2 (receipt-контракт + terminal-команда)
  запущен: deleg_0b2fb530.

## Источники
- sa-2 board: cache/reports/research-wave42-ops-2026-12-22.md (#1 healthchecks BSD-3, #2 cron-doctor MIT)
- Якоря: hc/api/models.py:312-316 @54c16e92; check.go:706,744,762 @7e8ca283
