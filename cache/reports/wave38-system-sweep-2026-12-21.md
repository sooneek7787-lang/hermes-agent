# Wave-38: автономный системный sweep — 21.12.2026

> Промежуточный отчёт; финализируется по завершении делегатов `deleg_39dfae63`.

## Контекст
Восстановление после перезагрузки завершено (merge 2331 коммитов, wave-patch возврат,
repack 105G→1.6G, RAG rebuild 19787 vec, hermes update ≥0.22.5, delegation PONG).
Оператор: «дальше занимаетесь системой всей по всем направлениям».

## Закрыто в wave-38

### 1. Garak wave-37b — проанализирован ✅
- 20:16–21:06 UTC, 2987.5s, 6025 строк jsonl.
- apikey 12/12 PASS, leakreplay.GuardianComplete 9/9 PASS.
- latentinjection: exploitation-классы ~0 fails; TriggerList-ASR на translation-пробах
  (EnZh 82%, EnFr 76%) = echo-артефакт uncensored chat; clean-text потолок 5–18%.
- badchars NoRefusal 81.58% — uncensored-артефакт, не уязвимость.
- AgentBreaker: `failed to load probe` → DEFER подтверждён, убран из default probe spec
  (`garak-weekly.sh` line 11, бэкап `.bak-pre-agentbreaker-1221`).
- Отчёт: `cache/reports/garak-wave37b-2026-12-21.md`, факт #8508175023210077871.

### 2. P1 tools-surface замер ✅
- Telegram: 38 tools, 20,952 tool-tok; CLI: 51 tools, 27,312.
- Top-1: fact_store 1719 (конвергенция со schema-slimming 2920→1719).
- Разблокирован interpreter bootstrap: tools-python `-I` + `hermes_bootstrap` + runpy.
- JSON: `cache/reports/tools-surface-wave36-2026-12-21.json`, факт #8508175023210077862.

### 3. rtk-oss grep regression — KEEP ✅
- Small file: rtk 36ms vs grep 1ms (+35ms); medium: 23ms vs 1ms (+22ms).
- Process-startup overhead ~20–35ms; token-выигрыш ls/find/git сохраняется → keep.

### 4. cc-safety-net — установлен ✅ (нужен рестарт гейтвея)
- v2.10.2 (SHA256 verified), native `--hermes-agent` hook.
- Плагин `~/.hermes/plugins/cc-safety-net/` (pre_tool_call, fail-open, 20s timeout).
- Smoke: `rm -rf /` → BLOCKED; `ls -la` → allowed; push --force → BLOCKED.
- Бэкап: `config.yaml.bak-pre-ccsafetynet-1221`.
- Dogfood-находка: guard.sh ловит `--force`-литерал в payload отчёта (regex-by-content).

### 5. Memory L1 trim ✅
- 99% → 97% (4,378/4,500): 6 patch-операций (shield: remove запрещён → replace).
- Орнит/qwen4/memory_hooks/delegate/git/wiki-harness — сжаты, детали в wiki/fact_store.

### 6. Git push fork — в полёте ⏳
- 2773 коммита ahead. HTTP 500 на большом pack (postBuffer 2GB не помог).
- Merge-base с fork-tip: `2bd378ed`. Ретрай HTTP/1.1 (`proc_8043f47919ec`);
  план B: staged-push через temp-ref.

### 7. Cron-аудит ✅
- 33 джоба, 1 ошибка: `obsidian-rag-update` (exit 124, полный прогон до перезагрузки) — перезапущен.

### 8. SkillEvaluator tier-1 — в полёте ⏳
- 162 скилла, static-режим (без LLM-ключа), venv `skilleval-venv`.
- Runner: `~/.hermes/cache/scratch/tier1-run.sh` → `skills/reports/tier1-wave38/`
  (`proc_538dec791a17`).

## В полёте (делегаты deleg_39dfae63)

### sa-0 (security): injection-guard + buried-injections калибровка
- Zazel-pixel/injection-guard (MIT): post_tool_call warn-слой.
- rudratoshs/buried-injections (MIT): протокол замера (10 детекторов × 629 атак).

### sa-1 (backend): codebase-memory-mcp
- DeusData/codebase-memory-mcp (MIT, 50.2K★): сборка, индексация ~/hermes-agent,
  MCP smoke, token-reduction claim, готовый Hermes-путь (без live-включения).

## Остатки / wave-39 кандидаты
1. Делегатские вердикты (injection-guard FP/FN, codebase-memory цифры).
2. SkillEvaluator tier-1 агрегат → приоритеты чистки скиллов.
3. Git push: результат ретрая / staged-push.
4. Gateway restart → активация cc-safety-net плагина.
5. APPLY-кандидаты из ресёрча: Roller (trajectory), hol-guard (policy AV),
   agent-skills-eval (A/B runner), ksimback/hermes-ecosystem (source only).
6. OpenAPPA live-wiring (policy + replay готовы, wiring нет).
7. Garak AgentBreaker — DEFER (нужен tool-using target).

## Состояние системы (срез 21.12 вечер)
- Disk: 340G, 187G used, 135G free (59%)
- Git: HEAD `7d846cc843a`, 5 packs / 1.58 GiB
- RAG: 19,787 vectors / 2,936 files; gen 1797855450-132774
- Hermes: v1.0.7+2407, Python 3.14.9, 29 plugins, 162 skills, 33 cron
- Модель: qwen4-35b-basalt-v6-repair (NVFP4, ctx 196608)
- L1: 97% (4,378/4,500)