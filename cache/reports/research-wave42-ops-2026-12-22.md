# Wave-42 / lane sa-2: GitHub deep-research — ops-зона Hermes

**Дата:** 2026-12-22 · **Lane:** sa-2 · **Профиль:** cto (subagent)
**Метод:** gh api `search/repositories?q=<urlencoded>&sort=stars` → финалисты → `gh api repos/<r>` (stars, license.spdx_id) + raw LICENSE (второй источник) → file:line-якорь по ПОЛНОМУ SHA (`gh api contents/<path>?ref=<sha> --jq .content` → base64 -d → grep -n). Живой baseline — grep по `~/.hermes/scripts/`, `~/.hermes/plugins/`, `~/.hermes/profiles/*/config.yaml`, `~/.hermes/cron/jobs.json` (не по памяти).

## Живой baseline (снимок, 2026-12-21/22)

| Подсистема | Факт live | Чем покрыт | Чем НЕ покрыт |
|---|---|---|---|
| G1 cron | 34 джоба (31 cron + 3 interval), все last_status=ok; ночное окно: obsidian-rag-update 00:00, graphrag-nightly 01:30, sqlite-export 04:30, rag-canary пн 06:00 | `cronwatch.py:167` (interval-jobs), `:194` (never-run для interval), `:237-252` (watchdog heartbeat stale), `:268` (escalation-block.signal); dispatcher-log → missed-dispatch детект | stale-джобы (dead code/дубли): нет expected-schedule сверки; конкуренция ночного окна: нет guard'а; last_status=error у no_agent: детект есть только «в момент», нет ретро-аудита |
| G2 delegation | `delegation-receipts` v0.3.0 УСТАНОВЛЕН (dacheah), backend = `profile_routes` (profiles/default/config.yaml:15) | `engine.py:37` CONTRACT_VERSION=1, `:95` Verdict, `:572` def verify — контракт receipt (status/changed/verified/left), read-back claimed-файлов | **не wired**: backend≠receipts → дети-исследователи не обязаны давать receipt → APPLY-заявления unverifiable; `cross_session_messaging.py:204-238` handoffs.db — platform-handoff, не subagent-верификация |
| G3 git | `remote.origin.promisor=false`, `partialclonefilter=` (пусто) — clone починен repack'ом; остаток: 1388 truly-lost objects, push 403 → squash-workflow | plumbing-merge + gh api fast-forward (ручной workflow) | нет периодического `git fetch --refetch`/проверки missing-объектов; нет детекта promisor-расхождения до пинa |
| G4 hooks | cto-profile: `pre_tool_call` guard.sh (timeout 10, fail_closed); каталог agent-hooks: guard.sh, secret_scan.py, ecc-config-protection.py, ecc-check-console-log.py, injection-guard/; плагин cc-safety-net | guard.sh → 3 блок-ветки (secret/config/console) | hook-latency бюджет: не измеряется; duplicate-detection guard.sh vs cc-safety-net: ручной allowlist-дрейф (2→0 руками); rollback при block-storm: нет протокола |
| G5 escalation | `cronwatch.py:268` пишет escalation-block.signal; плагин escalation-governor + скилл; rag-eval.py:49 проверяет jsonl-трипы | детект рекурсии cron-агентов | **после детекта**: нет автоматики (кто читает signal, что делает, когда сбрасывает) |

## Adoption board

| # | Кандидат | Gap | Stars | License (spdx / raw) | Anchor (полный SHA) | Effort | Маппинг | Вердикт |
|---|---|---|---|---|---|---|---|---|
| 1 | healthchecks/healthchecks | G1 | 10635 | BSD-3-Clause / BSD-3 ✓ | hc/api/models.py:312-316 @54c16e92 | S | патч cronwatch.py | **APPLY** (идея+cronsim) |
| 2 | NovaLux12/cron-doctor | G1 | 1 | MIT / MIT ✓ | check.go:706,744,762 @7e8ca283 | S | патч cronwatch.py | **APPLY** (адаптация checkStaleCrons) |
| 3 | ipanalytics/Agent-Cron-Evals | G1 | 1 | NOASSERTION / MITNC-1.0 | checks.py:1,38 @93c555e4 | S | чек-лист cronwatch | **DEFER** |
| 4 | dacheah/delegation-receipts | G2 | 0 | MIT / MIT ✓ | local engine.py:37,95,572 | S | патч config backend | **APPLY** (wiring) |
| 5 | a2aproject/A2A | G2 | 27037 | Apache-2.0 / Apache-2.0 ✓ | specification/a2a.proto:187 @bdd9c9ed | L | новый слой | **DEFER** |
| 6 | acoyfellow/terrarium | G2 | 4 | MIT / MIT ✓ | docs/REFERENCE.md:106 @654267e4 | — | дубль #4 | **REJECT** |
| 7 | HaleTom/git-bloblessify | G3 | 3 | none / LICENSE отсутствует | git-bloblessify:54-56,158 @94e74784 | S | скрипт promisor-репо | **DEFER** (идея: fetch --refetch) |
| 8 | Reedbeta/git-partial-submodule | G3 | 37 | Apache-2.0 / raw нет → не подтверждён | git-partial-submodule.py:158 @bd8bb4e7 | S | скрипт submodules | **DEFER** (идея) |
| 9 | evilmartians/lefthook | G4 | 9117 | MIT / MIT ✓ | internal/command/run.go:29,182 @088af2c3 | S | замер latency hooks | **DEFER** (идея: parallel/budget-замер) |
| 10 | pre-commit/pre-commit | G4 | 15746 | MIT / MIT ✓ | pre_commit/store.py:59 @60fc0f46 | M | git-hook фреймворк | **DEFER** (не тот слой) |
| 11 | liuchunwei732-cmyk/loopbuster | G5 | 75 | MIT / MIT ✓ | src/loopbuster/circuit.py:42,55 @e059f2d4 | M | патч escalation-governor | **APPLY** (circuit-breaker) |
| 12 | yaoyuxiang-gnn/agent-guard | G5 | 21 | MIT / MIT ✓ | src/agentguard/loop.py:183,243,304,385 @1441643d | M | патч escalation-governor | **APPLY** (детекторы) |
| 13 | RelayPlane/proxy | G5 | 212 | MIT / MIT ✓ | src/circuit-breaker.ts:23 @85e22bf8 | L | прокси на пути инференса | **DEFER** (второй процесс, 1 GPU-слот) |
| 14 | nujovich/hermes-telemetry | G5 | 53 | MIT / MIT ✓ | budget.py:48,158 @91beef1d | M | Hermes-плагин | **APPLY** (enforcement-mode) |

Итого: 6 APPLY (включая wiring), 6 DEFER, 1 REJECT, 0 чистых ALREADY-COVERED (receipts-плагин — ALREADY-COVERED по коду, но не wired → вердикт APPLY на wiring).

---

## Детали по кандидатам

### G1 — Cron-губернанция

**1. healthchecks/healthchecks** — https://github.com/healthchecks/healthchecks
- 10635★, обновлён 2026-12-21, 61 open issue. License: spdx `BSD-3-Clause`; raw LICENSE — BSD-3 текст («Copyright (c) 2015, Pēteris Caune…» — двухпунктовый BSD) ✓
- SHA `54c16e9243a4e43a695ca24b1d547f266aa7fe17`. Якорь: `hc/api/models.py:312-316` — kind=="cron" && status=="up" → вычисление **ожидаемого следующего пинга** из cron-расписания (cronsim, tz-aware, DST): «The complex case, next ping is expected based on cron schedule». `:16` `from cronsim import CronSim`, `:42` CHECK_KINDS simple/cron/oncalendar.
- Механизм: расписание → expected-run-time → «прошёл expected, пинга нет» = dead/stale job. Это ровно недостающий паттерн: cronwatch сверяет «последний запуск в пределах grace», но не сверяет «джоб вообще должен был запуститься к X».
- Минимальная адаптация: в cronwatch.py — для каждого cron-джоба вычислять ожидаемый следующий запуск (pip `cronsim`, чистый Python, без Django); «expected прошёл + нет записи в dispatcher-log» → MISSED-STALE инцидент. Дёшево: cronsim один pip-пакет.
- Effort **S** · риск **низкий** (аддитивная проверка, не трогает существующие ветки) · патч > сервис ✓

**2. NovaLux12/cron-doctor** — https://github.com/NovaLux12/cron-doctor
- 1★, MIT (spdx `MIT`; raw LICENSE — «MIT License / Copyright (c) 2026 NovaLux12») ✓. SHA `7e8ca2836f15a80bb9ccdc4756bd6d3238503622`.
- Якоря: `check.go:107-108` («5. stale crons» → checkStaleCrons), `:706` func checkStaleCrons, `:744` «no state after N days — may never have run», `:762` «never run (lastRunAtMs is zero)», `:830` stale-strikes.md (strikes-файл).
- Механизм: аудит **OpenClaw** cron/heartbeat health: schedule validity, models, providers, stale jobs; strikes-эскалация. Схема jobs/state близка к Hermes (OpenClaw-родня).
- Адаптация: перенести логику checkStaleCrons на `~/.hermes/cron/jobs.json` + runs-state: «created N дней назад, lastRunAtMs==0» и «no state after N days» → stale-инцидент в cronwatch. Go→Python, ~100 строк.
- Effort **S** · риск низкий · **APPLY** вместе с #1 (одна задача: stale-детект в cronwatch).

**3. ipanalytics/Agent-Cron-Evals** — https://github.com/ipanalytics/Agent-Cron-Evals
- 1★. License: spdx `NOASSERTION`; raw LICENSE = «MIT + NO CLAUDE License (MITNC-1.0), SPDX-License-Identifier: LicenseRef-MITNC-1.0» — кастомная MIT-с «no-clause». Не копировать код без разбора clause → **только идеи**. SHA `93c555e462f716014d206608a6d8384e858865c1`.
- Якорь: `agent_cron_evals/checks.py:1` — «freshness, status, delivery errors, streaks, stale state files»; `:38` check_job.
- Вердикт **DEFER**: пересечение с #1+#2 закрыто ими; кастомная лицензия; 1★. Взять чек-лист «streaks / delivery errors» как список проверок cronwatch — бесплатно, без кода.

### G2 — Delegation-верификация

**4. dacheah/delegation-receipts** — https://github.com/dacheah/delegation-receipts — **уже на хосте**
- 0★ (GitHub), MIT (spdx `MIT`; raw «MIT License / Copyright (c) 2026 Daniel Cheah») ✓. SHA `60cf2445a45d66df8592e21adae276ac64b035d8`.
- Локально: `~/.hermes/plugins/delegation-receipts/` v0.3.0. Якоря (локальный файл): `engine.py:37` CONTRACT_VERSION=1, `:95` class Verdict, `:572` def verify. Контракт: ребёнок заканчивает ответ receipt-блоком (status: ok|partial|blocked|failed; changed: []; verified: <одна команда>; left:); плагин проверяет существование claimed-файлов, сверяет с tool-history ребёнка, ограниченный набор форм команд, опциональный re-run (off по умолчанию).
- **Ключевой факт:** `profiles/default/config.yaml:15` — `delegation.backend: profile_routes`, receipts **не wired**. plugin.yaml требует `delegation.backend: receipts`. Отсюда живая дыра G2: APPLY-заявления детей unverifiable, ложные P1 из sandbox проходят.
- Адаптация: (а) проверить, совместим ли receipts-backend с profile_routes (routing.py в плагине — смотреть, умеет ли он прокси-ровать профильные маршруты); если да — переключение backend = одна строка; если нет — минимальный мост: profile_routes вызывает `verify()` плагина на завершении ребёнка.
- Effort **S** · риск **средний** (смена backend — дёгтя в prompt-caching нет: receipt-контракт goes через description delegate_task, но прогонять на одном задании) · патч config > сервис ✓
- Вердикт **APPLY** (wiring). Это главный кандидат волны.

**5. a2aproject/A2A** — https://github.com/a2aproject/A2A
- 27037★, Apache-2.0 (spdx + raw «Apache License Version 2.0») ✓. SHA `bdd9c9edfaeb11c33714fee059bd73c65ddda4d9`. Якорь: `specification/a2a.proto:187` enum TaskState (lifecycle: submitted/working/input-required/completed/failed/canceled), `:213` Task.state REQUIRED, `:683` TaskStatus.
- Механизм: канонический task-lifecycle + artifacts для inter-agent верификации. У нас cross_session_messaging.py:4 уже ссылается «Hermes A2A protocol».
- Вердикт **DEFER**: протокольный слой (SDK, server, discovery) — L, нужен interop между чужими агентами; receipts (#4) закрывает верификацию на месте. Держать как источник vocabulary (state-машина) для контракта children.

**6. acoyfellow/terrarium** — https://github.com/acoyfellow/terrarium
- 4★, MIT (spdx + raw «MIT License / Copyright (c) 2026 Jordan Coeyman») ✓. SHA `654267e49613622d6061feefab228ece411486ef`. Якорь: `docs/REFERENCE.md:106` (gate:effect receipt); receipt-данные `effect/receipts/*.json`.
- Вердикт **REJECT**: паттерн receipt уже в #4; terrarium — JS-приложение (app/src/main.js + sw.js), 4★, верификация через effect-гейт — дубль.

### G3 — Git-гигиена promisor-репо

**7. HaleTom/git-bloblessify** — https://github.com/HaleTom/git-bloblessify
- 3★, license: spdx `none`, raw LICENSE **отсутствует** (дерево = один файл `git-bloblessify`) → лицензия не подтверждена → **только идея/команды**, не код. SHA `94e74784b5c2da0738b5eb6492c3cb1b8d31aa95`.
- Якоря: `:54-56` — `git config remote.<r>.partialclonefilter blob:none` + promisor-конфиг; `:158` — **`git fetch --refetch --tags --no-auto-gc`**; `:164` — fetch-pack --refetch через alternate.
- Механизм: репозиторий как blobless-promisor + периодический `--refetch` как ремонт missing-объектов.
- Вердикт **DEFER** (как скрипт): живой ~/hermes-agent уже починен (promisor=false после repack 105G→1.6G). Взять **команду** `git fetch --refetch` в ночной git-drift-monitor.sh (~/hermes-agent/cache/… /scripts/git-drift-monitor.sh уже есть) + раз в N ночей прогонять `git fsck` и логировать missing-объекты; 1388 lost objects зафиксировать как baseline, алерт — на прирост. Effort S. Риск: refetch тянет blobs (сеть) — только по расписанию.

**8. Reedbeta/git-partial-submodule** — https://github.com/Reedbeta/git-partial-submodule
- 37★, spdx `Apache-2.0`; raw LICENSE — **файла нет в дереве** (только README.md + git-partial-submodule.py) → spdx без подтверждения текстом → **идея, не код**. SHA `bd8bb4e7ace4a932455ac06a847314679194493c`. Якорь: `git-partial-submodule.py:158,232` — clone/fetch `--filter=blob:none` для субмодулей.
- Вердикт **DEFER**: субмодульный кейс; у нас worktree/promisor-схема своя. Подтверждает паттерн `--filter=blob:none` как штатный git-механизм (наши promisor-проблемы — следствие clone без filter + потерянных объектов, лечится refetch/re-clone с filter).

**Итог G3:** комьюнити-практика = git-native (`--filter=blob:none` re-clone, `git fetch --refetch`, `git fsck`, git-maintenance), не отдельные сервисы. Минимальная адаптация: ночной `git fsck` + счётчик missing-объектов в git-drift-monitor.sh; `--refetch` по расписанию; документировать squash-workflow как штатный push-путь (403 — GitHub-side restriction на promisor-clone).

### G4 — Hook-治理

**9. evilmartians/lefthook** — https://github.com/evilmartians/lefthook
- 9117★, MIT (spdx + raw «The MIT License (MIT) / Copyright (c) 2019 Arkweid») ✓. SHA `088af2c3977d349e5ed15fade506912d3ef0aa5e`.
- Якорь: `internal/command/run.go:29` — `errPipedAndParallelSet` («conflicting options 'piped' and 'parallel'»), `:182-183` валидация; `docs/configuration/parallel.md`.
- Механизм: hook-менеджер с **parallel-исполнением** групп + piped/parallel-конфликт как явная ошибка конфигурации. Переносимая идея для G4: hooks исполняются последовательно (guard.sh 6 линков, timeout 10 на каждый) → латентность не измеряется; lefthook-подход = budget + parallel там, где линки независимы.
- Вердикт **DEFER** (Go-бинарь, git-hook слой): взять **идею замера** — обёртка в guard.sh: время каждого линка в jsonl (hook-latency budget), алерт при p95 > бюджета. Rollback-протокол: `guard.sh.bak-pre-wave19` уже живёт в agent-hooks/ → формализовать: последний .bak = rollback-точка, block-storm = auto-disable линка с логом.

**10. pre-commit/pre-commit** — https://github.com/pre-commit/pre-commit
- 15746★, MIT (spdx + raw «Copyright (c) 2014 pre-commit dev team…» MIT-текст) ✓. SHA `60fc0f46df50e81255d3db66477bcea4222f5155`. Якорь: `pre_commit/store.py:59` class Store (管理 env-кэшей по ревизиям).
- Механизм: фреймворк git-hooks с кэшированием окружений и stages (commit/push/manual/manifest).
- Вердикт **DEFER**: не тот слой (git-hooks, не tool-hooks Hermes); ценность = идея кэширования окружений линков (наши линки — python3, уже дёшево). Duplicate-detection guard.sh vs cc-safety-net: ни один не решает; решение — матрица покрытий (regex-категории per линк) руками, один раз.

### G5 — Escalation-governor: автоматика после детекта

**11. liuchunwei732-cmyk/loopbuster** — https://github.com/liuchunwei732-cmyk/loopbuster
- 75★, MIT (spdx + raw «MIT License / Copyright (c) 2026 Jake Liu») ✓. SHA `e059f2d42573d7960d2c629f4315a3db81f24a78`.
- Якоря: `src/loopbuster/circuit.py:42` `_signature(tool, args)`, `:55` class CircuitBreaker; `:20` BreakerAction; + guards.py/similarity.py/strategies.py (unified anti-dead-loop toolkit: detection, budget ceiling, state).
- Механизм: circuit-breaker поверх сигнатур tool-вызовов: повтор/cycle → breaker-action (warn/block). Переносимо: escalation-block.signal уже есть (cronwatch:268) → после детекта рекурсииbreaker должен **сам** действия: (1) пометить signal прочитанным, (2) block новых dispatch'ейентов профиль-агента до ручного сброса, (3) strike-эскалация оператору (паттерн stale-strikes из cron-doctor:830).
- Effort **M** · риск средний (ложный block → dead-man'ский таймер сброса) · патч escalation-governor ✓

**12. yaoyuxiang-gnn/agent-guard** — https://github.com/yaoyuxiang-gnn/agent-guard
- 21★, MIT (spdx + raw «MIT License / Copyright (c) 2026 Yuxiang Yao») ✓. SHA `1441643dd50698580f28758299350549e0d6bc21`.
- Якоря: `src/agentguard/loop.py:94` call_signature, `:154` LoopVerdict, `:183` Detector, `:243` RepeatDetector, `:304` CycleDetector, `:385` SimilarityDetector.
- Механизм: три детектора (repeat/cycle/similarity) + budget caps + circuit breakers, zero-deps Python. Переносимо: **SimilarityDetector** — эвристика, что ловит не точный повтор (наши рекурсивные cron-агенты дрейфуют по формулировкам, точный sig-match их не берёт).
- Effort **M** · риск средний · патч escalation-governor (вместе с #11 одной задачей: детекторы + breaker).

**13. RelayPlane/proxy** — https://github.com/RelayPlane/proxy
- 212★, MIT (spdx + raw «MIT License / Copyright (c) 2026 Turley Designs») ✓. SHA `85e22bf81bf53b638087ca5eaafa46a6c710bae8`. Якорь: `src/circuit-breaker.ts:12,23` CircuitState CLOSED/OPEN/HALF-OPEN, class CircuitBreaker extends EventEmitter; + budget.ts, agent-tracker.ts, cost-ledger.ts.
- Механизм: local-first LLM-прокси: метит каждый agent-run и «kills runaways» — budget/reservations, anomaly, alerts.
- Вердикт **DEFER**: отдельный процесс **на пути инференса** (127.0.0.1:9292 → proxy → lmstudio) — второй демон в одном GPU-слоте, TypeScript; breaker-механика уже берётся из #11/#12. Держать как референс breaker-стейт-машины.

**14. nujovich/hermes-telemetry** — https://github.com/nujovich/hermes-telemetry
- 53★, MIT (spdx + raw «MIT License / Copyright (c) 2026 nujovich») ✓, 23 open issues (живой). SHA `91beef1d6778053173afdffafd19107a1d57c7a0`.
- Якоря: `budget.py:48` start_budget_watcher, `:87` stop_budget_watcher, `:158` set_enforcement_mode, `:189` get_enforcement_mode, `:194` is_enforcing.
- Механизм: **Hermes-native** плагин: budget enforcement + observability, enforcement-mode (enforce/monitor) — «stops runaway costs». Переносимо: enforcement-mode паттерн для escalation-response: governor после детекта переключает профиль в `enforcing` (лимит dispatch/токенов) и мониторит, не блокируя намертво.
- Effort **M** · риск средний (чужой плагин на живом Hermes — читать __init__/plugin.yaml до установки) · патч/плагин ✓

---

## Вердикты (свод)

- **APPLY (6):** #1+#2 (stale-детект cronwatch: cronsim-ожидаемое-расписание + checkStaleCrons-адаптация; одна задача, S), #4 (receipts wiring — главная находка: плагин установлен, backend=profile_routes; S), #11+#12 (breaker+детекторы в escalation-governor; одна задача, M), #14 (enforcement-mode; M, читать до установки).
- **DEFER (6):** #3 (кастомная лицензия MITNC-1.0, чек-лист забрать бесплатно), #5 A2A (L, interop не нужен; vocabulary), #7/#8 (лицензии не подтверждены raw; взять команды `git fetch --refetch`/`--filter=blob:none` + ночной fsck-счётчик), #9 (замер latency — идея, не бинарь), #10 (не тот слой), #13 (второй прокси-процесс; референс стейт-машины).
- **REJECT (1):** #6 terrarium (дубль receipts-плагина, 4★, JS).
- **ALREADY-COVERED (по live-grep):** dispatch-skipping мониторинг (cronwatch missed-ветки), watchdog heartbeat (cronwatch:237-252), interval-jobs исключение (cronwatch:167,194), receipt-контракт как код (локальный engine.py:572), promisor-ремонт (remote.origin.promisor=false после repack), handoff-DB (cross_session_messaging.py, но другой слой).

## Риски внедрения (top-3)

1. **#4 receipts wiring** — смена delegation.backend затрагивает prompt delegate_task (контракт в description = часть prompt-prefix). Прогнать одно задание, сверить, что profile_routes-маршруты не потерялись (routing.py плагина). Откат = строка config.
2. **#1/#2 stale-детект** — cronsim должен парсить те же выражения, что Hermes-парсер; расхождение DST/таймзон → ложные MISSED. Grace = 1 интервал, как в существующей grace()-ветке.
3. **#11/#12 breaker** — ложный block живого агента. Митigation: dead-man'ский таймер (breaker сам открывается→закрывается по heartbeat, паттерн cronwatch) + strikes-эскалация только на 3-й strike.

## HANDOFF

```yaml
handoff:
  lane: sa-2
  wave: 42
  artifact: cache/reports/research-wave42-ops-2026-12-22.md
  branch: hermes-subagent/subagent-sa-0-5d55330c
  method: gh search (urlencoded) -> repos api (stars, license.spdx_id) -> raw LICENSE -> contents?ref=<full-sha> base64 -> grep -n; live baseline grep по ~/.hermes
  live_baseline:
    jobs: 34 (31 cron + 3 interval), все ok
    backend: profile_routes (receipts-плагин v0.3.0 установлен, НЕ wired)
    promisor: remote.origin.promisor=false, partialclonefilter пусто; остаток 1388 lost objects
    hooks: cto pre_tool_call guard.sh timeout=10 fail_closed; 6 линков; latency не измеряется
    escalation: cronwatch:268 escalation-block.signal; пост-детект автоматики нет
  board:
    apply: [healthchecks(idea+cronsim), cron-doctor(adapt), delegation-receipts(wiring!), loopbuster+agent-guard(breaker), hermes-telemetry(enforcement)]
    defer: [Agent-Cron-Evals(MITNC лицензия), A2A(L/interop), git-bloblessify+git-partial-submodule(лицензия не подтверждена->команды), lefthook(latency-идея), pre-commit(слой), RelayPlane(2-й прокси)]
    reject: [terrarium(дубль receipts)]
  facts_for_store:
    - entity=cto G2: delegation-receipts v0.3.0 на хосте (engine.py:572 verify), backend=profile_routes -> children не дают receipts -> APPLY unverifiable; wiring = главная задача
    - entity=cto G1: stale-детект отсутствует (только grace-последнего запуска); healthchecks hc/api/models.py:312 cronsim expected-next-ping; cron-doctor check.go:706 checkStaleCrons — адаптация S
    - entity=cto G3: лицензия git-bloblessify=none и git-partial-submodule raw-нет -> idea-only; команды: git fetch --refetch, --filter=blob:none; ночной git fsck счётчик missing-объектов
    - entity=cto G5: post-detect автоматика = circuit-breaker (loopbuster circuit.py:55 / RelayPlane circuit-breaker.ts:23 CLOSED/OPEN/HALF-OPEN) + enforcement-mode (hermes-telemetry budget.py:158)
  not_verified:
    - совместимость receipts-backend с profile_routes (routing.py плагина не читан до конца)
    - текст MITNC-1.0 clause «no-clause» (для кода #3 не нужен — DEFER)
    - star-счётчики — срез 2026-12-21/22
  open_questions:
    - ночное окно (00:00 rag-update / 01:30 graphrag / 04:30 sqlite-export+replay) — разнести или lock-файл; вне board, решение оператора
```

*Ponytail-хвост: не читан до конца routing.py receipts-плагина (вопрос совместимости backend'ов) и полный текст MITNC-1.0; RelayPlane/lefthook/pre-commit верифицированы по мета+якорю, но их исходники не читались на зрелость — они DEFER, это допустимо.*