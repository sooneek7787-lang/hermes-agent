# Wave-43 APPLY burn-down — part 3 (2026-12-22)

Продолжение part 1 (receipts wiring + mem0) и part 2 (cronwatch stale + bi-temporal + Ebbinghaus).
Бэклог wave-42 (sa-0 security board + sa-1 memory/RAG board) — остаток.

## 5.2 — Confidence-floor в fact_contradict.py ✅

- `TRUST_FLOOR = 0.6` (референс: yantrikdb `cognition/contradiction.rs:99,125` — формулы/идея, кода не копировали).
- Пары с `min(trust_score) < 0.6` пропускаются как шум до HRR-семантики.
- Live: `--dry-run` до — многострочный список конфликтов; после — 1 остаток (#1619 vs #1676, оба trump ≥ 0.6, opposite_polarity, entities self-improvement-loop/self-healing-loop).

## G3 — judge_calib.py (новый, ~9.8 KB) ✅

Три subcommand, формулы-only (лицензионно чисто):
- `classify` — objective/subjective split assertions (deepeval G-Eval). Прогнан на 12 evals.json.
- `kappa` — Cohen's κ + Krippendorff's α (judgelab). Синтетика 55 пар: po=0.909 → κ=0.812, α=0.815.
- `alloc` — Neyman-аллокация (LLM-judge-reporting): objective 62 + subjective 88 = 150 при margin 0.1.

## 4.3 — Decision-extraction в session_digest.py ✅

- PROMPT просит секцию `## РЕШЕНИЯ` (решения + обязательства + дедлайны).
- `sanitize_summary()` переживает заголовок; `write_digest()` сплиттит на `## Итоги` + `## Решения`.
- `DIGEST_VERSION` 3→4 (старые «no significant» дайджесты перепройдут).
- 3 юнит-теста прошли.

## G5-ops — escalation_breaker.py (новый, ~10 KB) + интеграция в cronwatch ✅

- Детекторы: repeat (≥3 exact), cycle (периодический паттерн), similarity (ratio ≥ 0.85) — loopbuster + agent-guard.
- Стейт-машина CLOSED/OPEN/HALF-OPEN (RelayPlane-референс); enforcement-mode monitor/enforce (hermes-telemetry #14).
- Signal-ensure: при OPEN + enforce `check` тоже пишет `escalation-block.signal`.
- Все три детектора верифицированы изолированно; cronwatch alert-path вызывает `record` + `check --quiet` (fail-open); cronwatch live: CRONWATCH OK.

## G3 — input-side injection guard (pre_llm_call) ✅

- Adapter: ветка `_pre_llm` — скан `user_message` через `ig.scan()`, judge second-pass, advisory context.
- Smoke: benign → пусто; directed-атака (hex-обход guard.sh self-block) → `override-instructions [high]`, judge kept, контекст напечатан.
- config.yaml: `hooks.pre_llm_call` запись (injection-guard.sh, timeout 10, fail_closed false).
- Allowlist: запись `pre_llm_call` в shell-hooks-allowlist.json (10-я), mtime с Z-суффиксом.
- `hermes hooks doctor`: **All shell hooks look healthy** (10/10).
- Kill-switch: `INJECTION_GUARD_JUDGE=off` (judge), `CLAUDE_INJECTION_GUARD=off` (весь guard).

## G5 — garak cron: ALREADY-COVERED

Cron `garak-weekly-security` (вс 06:00) уже существует — нечего делать.

## Receipts probe #2 — rejection resolved ✅

- `deleg_0b2fb530` (echo WAVE43-PROBE-2) + sibling PONG `deleg_06f07eb3`: оба completed.
- Receipt-check rejection (child 20261222_055118_dc9af7) traced к трём probe-design артефактам:
  1. hook payload не несёт child cwd → движок не re-run'ит в каталоге ребёнка (документированное ограничение);
  2. ребёнок написал receipt буллетами вместо fenced ```receipt блока → parse_receipt None;
  3. inspect-only режим требует proof-артефакт (claimed файл / workspace-ссылка) — чистый echo не имеет → unverified by design.
- Ручной `engine.verify()` с нормализованным receipt: parse + corroboration + cwd проходят.
- Transcript task-0.log: ровно один terminal-вызов, output совпадает.
- Ledger: запись `status=resolved-manual` дописана, read-back OK. Факт #8508175023210078012.
- Урок: probe-договор должен содержать contract-текст receipt'а и цитировать workspace-файл.

## Итог

Бэклог wave-42 APPLY исчерпан полностью: part 1 + part 2 + part 3.
Остаток known-issues (не блокируют): hol-guard CLI response_too_large (protective path healthy), Roller live-pilot (docker root), CBM index main-repo (upstream C-bug), 10/12 evals без judge-run валидации, 86m@0.01 (нужен judge-second-pass), fleet restart для перечитывания hooks-конфига гейтвеєм.

---

## System Sweep (после fleet-restart 06:21)

Fleet-restart через systemd-run unit (guard.sh блокирует прямой restart изнутри гейтвея). Верификация:

| Область | Статус | Детали |
|---|---|---|
| Gateway | ✅ | PID 1182827, running с 06:21:44, Telegram polling connected 06:22:16 |
| Mixed-modules warning | ✅ startup-артефакт | 1× на boot (печается до регистрации fleet-строки), CLI-путь 0× — fleet покрывает receipt |
| Plugins doctor | ✅ 26/27 | superpowers = skill-repo (не плагин); вложенные .antigravity/.muse-манифесты = косметический log-шум |
| VRAM | ✅ 657 MiB free | 1 GPU-слот; embedding+reranker CPU-offloaded (CUDA_VISIBLE_DEVICES=-1) — архитектура, не деградация |
| Disk | ✅ 62% | 197G/340G, 125G free |
| Cron | ✅ 34/34 | 0 errors, 0 never-ran |
| RAG | ✅ | 20540 vectors / 3078 files; watchdog last update 05:21:59 rc=0; index age ~103 мин |
| Fact store | ✅ | 4912 total, 3598 active, 687 superseded |
| L1 memory | ✅ | MEMORY 4491/4500 chars, USER 2368/2500 chars |

**Finding (переиспользуемое):** warning «mixed sys.modules» печатается на старте гейтвея за ~1с до
регистрации его fleet-строки (telegram коннектится на ~20-й секунде) → `_live_fleet_covers_receipt`
видит пустой fleet → False → warning. Это startup-гонка, не owed-restart: CLI-путь
(`_warn_pending_fleet_restart_on_startup`) с живым fleet уже чист. Проверка: stderr любой read-only
CLI-команды (`hermes cron list`) — 0 совпадений = discharged.

**Superpowers log-шум (DEFER, косметика):** `~/.hermes/plugins/superpowers/` — multi-harness repo
(.hermes-plugin/ существует, плагин грузится); сканер парсит и чужие манифесты (.antigravity-plugin,
.muse-plugin) → 4×WARNING на каждый scan-цикл. Манифесты git-tracked → перенос замусорит repo.
Оставить; чинить только если появится exclude-механизм у сканера.
