# Wave-43: APPLY burn-down (часть 1) — 2026-12-22

## G2 — Receipts wiring (sa-2 APPLY, топ-кандидат)

**Проблема:** `delegation-receipts` v0.3.0 установлен, но `delegation.backend = profile_routes`
(advanced-delegation). `routing.py:41` зеркалил только `model_map`-схему (`PARAMETER = "option"`),
`profile_routes`-схема (`PARAMETER = "profile"`) не покрыта → дети не производили receipts.

**Правки (все обратимы, откат = 1 строка config):**

1. `plugins/delegation-receipts/routing.py` — profile_routes-зеркало (+85 строк):
   `configured_profiles`, `profile_parameter`, `resolve_profile_route`. Чистые функции по образцу
   model_map-mirrors (те же rationale-комментарии: без импорта чужого плагина — «depending on
   another plugin's private module would break the day either side moved»). Дедуп имён, warn-once
   на мусорные записи, default-omit-фраза.
2. `plugins/delegation-receipts/__init__.py` — проваймер:
   - `task_parameters` мержит `option` + `profile` enum;
   - `route_task`: profile_routes первым, model_map fallback;
   - `description` перечисляет оба режима;
   - импорт расширен до 5 имён.
3. `tests/test_profile_mirror.py` — 4 теста (dedupe/description, enum/omit, resolve explicit/default/empty,
   provider-level routing + stub `agent.delegation_provider`).

**Верификация:**
- pytest: **96 passed, 2 skipped** (было 92+2 до правок).
- Backend switch: `hermes config set delegation.backend receipts` → `config.yaml:155 backend: receipts`.
- Reload БЕЗ рестарта гейтвея: `hermes plugins disable + enable delegation-receipts` →
  «Gateway reloaded plugins — active in the running gateway now» (guard.sh блокирует слово
  `restart` в payload из гейтвея; control-socket reload — легальный путь, `plugins_activation.py:193`).
- **Probe `deleg_06f07eb3`:** PONG, 9.27s, status=completed. Ledger `plugin-data/delegation-receipts/ledger.jsonl`
  получил первую строку: `receipt_present: false, status: unverified`, problem —
  «the child's working directory could not be proven from its own history and the hook payload
  carries no child cwd, so the cited command was not re-run».

**Вывод:** wiring жив — receipts-бэкенд перехватывает subagent_stop и пишет ledger. Остаточный
разрыв: receipt-артефакт ребёнка (`receipt_present: false`) — hook payload не несёт child cwd,
движок честно вердиктит `unverified` вместо false-pass. Кандидат wave-44: проброс cwd в hook
payload или child-side receipt write path.

## G2 — mem0 resolution-ход консолидации (sa-1 APPLY)

**Проблема:** `_llm_merge` всегда сливал near-dup пару (merge-or-fail). mem0-паттерн: отдельный
вердикт ADD/UPDATE/DELETE/NONE.

**Правка:** `~/.hermes/scripts/memory_consolidation.py`:
- `_llm_merge` → `(verdict, merged_text)`; промпт: первая строка вердикт, далее слитый факт;
  guard длины сохранён; нераспознанный вердикт → старый путь wave-22 (merge всего вывода, если
  прошёл guard);
- `consolidate`: merge_state ∈ {merged, deleted, none, failed}; `none` НЕ supersede'ит проигравшего;
  отчёт: `llm_deleted`, `llm_none_skipped`.

**Верификация:**
- Парсер юнит-тестом: update-ok/delete/none/garbage-fallback/update-no-body/LLM-down — все 6 веток.
- `py_compile` OK.
- Живой прогон `--no-llm` (тот же путь, что ночной cron 04:45): 369 пар, 15 bump, 15 supersede,
  ключи отчёта на месте, exit 0.
- Known (предсуществующий): `typed_edges_error: No module named 'hermes_cli'` — системный python3
  без bundled-окружения; не от этой правки.

## Факты

- `8508175023210078004` — receipts wiring: зеркало, backend switch, disable+enable reload, ledger-строка unverified (child cwd gap).
- `8508175023210078005` — mem0 resolution-ход: вердикты, парсер, живой прогон.

## Остаток wave-43 APPLY-бэклога

1. Receipt-артефакт ребёнка (child cwd в hook payload) — wave-44 кандидат.
2. G1: cronwatch cronsim + cron-doctor (sa-2).
3. sa-1: promptfoo stale-label preflight, judgelab kappa, LLM-judge-reporting formula, deepeval split, decision-extraction, Ebbinghaus λ.
4. sa-0: G3 pre_llm_call hook, G5 garak cron.
5. Cleanup: sa-3 worktree `subagent-sa-1-1ccdf3cf`.