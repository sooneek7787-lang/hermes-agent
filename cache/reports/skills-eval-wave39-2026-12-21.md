# Wave-39 — skills-eval: darkrishabh/agent-skills-eval (APPLY-прогон)

Дата: 21.12.2026. Ребёнок: `deleg_53e3d6a7` / worktree `subagent-sa-0-ea538cce`.
Хост: Linux, Hermes (profile cto), node 26.15.1, lmstudio `127.0.0.1:9292/v1`, модель `qwen4-35b-basalt-v6-repair` (target=judge).

## 1. Вердикт: APPLY (харнес принят; корпусные evals — волна доработки)

**agent-skills-eval** (MIT, 830★, v0.1.1) — test runner для agentskills.io-style скиллов:
A/B-прогон каждого eval в двух режимах (`with_skill` — SKILL.md в системном промпте,
`without_skill` — baseline), LLM-judge судит обе стороны по assertions, артефакты
JSON/JSONL + HTML-отчёт. CLI + TypeScript SDK, OpenAI-compatible provider из коробки.

**Что применили:**

1. **License dual-source:** `gh api repos/darkrishabh/agent-skills-eval --jq .license.spdx_id` → `MIT`; raw LICENSE (`Copyright (c) 2026 Rishabh Mehan`) → MIT. ✅ Два источника.
2. **Clone + build:** `gh repo clone` в `~/hermes-agent/cache/agent-skills-eval`, `npm install --ignore-scripts` + `tsc` → `dist/cli.js` работает (deps: commander, js-yaml; node ≥18).
3. **A/B-прогон на 5 tier1-failers** (13 evals × 2 режима = 26 target-вызовов + 26 judge-вызовов), локальная модель как target и judge, `--baseline --concurrency 1 --layout flat --no-report --log-format jsonl`.
4. **LM Studio проверена из песочницы:** `GET /v1/models` → 4 модели; chat-probe `PONG` → HTTP 200, 41 с (model load) / ~1 с decode.

## 2. Метрики прогона

Полный run: 28 eval-слотов (5 скиллов), 56 eval-end (28×2), 5 suite-end.
Стенд: 18:31–19:33 UTC (~62 мин wall), ~34 мин чистого model-time, 234 694 токена суммарно (target+judge).

| Скилл | with_skill | without_skill | Δ pass | Δ токенов | Δ времени |
|---|---|---|---|---|---|
| anti-slop-review | **1.000** | 0.625 | **+0.375** | +3833 | +10.5s |
| architecture-deepening-review | **1.000** | 0.875 | +0.125 | +825 | +5.6s |
| nvidia-skill-finder (18 evals) | 0.572 | 0.453 | +0.119 | +2590 | −7.5s |
| proactive-agent | **1.000** | 0.889 | +0.111 | +421 | +13.1s |
| rag-retrieval-calibration | **1.000** | 0.889 | +0.111 | −106 | −16.5s |
| **ИТОГО (assertions)** | **70/104 = 0.673** | **54/104 = 0.519** | **+0.154** | — | — |

Итог CLI: `passed: 70, failed: 34` (assertion-level, обе стороны).

**Ключевые наблюдения:**

- **4 из 5 скиллов дают с положительным lift'ом; 3 из 5 (anti-slop, proactive, rag-calibration) выходят на 1.000 with_skill.** Lift от скилла реален: без скилла модель импровизирует свою терминологию (anti-slop без скилла: «изобретает пятиуровневую иерархию Structure→Polish» вместо HARD_DEFECT/COHERENCE/TEMPLATE_RISK; rag-calibration без скилла: «Neither leader's score — the 3+3 gold set decides» вместо reranker-first вердикта).
- **nvidia-skill-finder — самый информативный кейс:** pos-кейсы 0.43→0.20 без скилла (+0.23 lift с ним), но **neg-кейсы деградируют 1.00→0.87** (−0.33 на двух): скилл провоцирует over-trigger — в neg-react-optimize with_skill-ответ добавляет «Minor aside: … the NVIDIA skills catalog has tooling…» и judge цепаёт assertion «Does not recommend any NVIDIA skill». Это ровно та цена implicit-invocation, которую скилл сам декларирует («Mention the NVIDIA catalog only as an optional aside») — aside есть, но judge строже.
- **Каталожные assertion'ы почти не выполнимы в single-shot** (нет tool-loop): 17/34 (ws) и 22/50 (wo) провалов — assertions про «Checks the live NVIDIA catalog / Invokes the skill finder». Т.е. ~половина fail-полосы nvidia — не качество скилла, а ограничение харнеса (один chat-completion на прогон, кастомный Provider с tool-loop не реализован). Это методологический потолок, не баг.
- **anti-slop-review — крупнейший lift (+0.375):** с скиллом модель выдаёт `Type: COHERENCE` / `Type: TEMPLATE_RISK` метки + `Evidence:` строки + `Smallest correction:` — всё из иерархии скилла. Без скилла — свой выдуманный словарь и «Flat defect» для paired CTA.
- **rag-retrieval-calibration — единственный с отрицательным Δ токенов (−106) и отрицательным Δ времени (−16.5s):** скилл короче, чем импровизация baseline (30.8s → 14.3s), при том же 1.000 pass. Дешёвый win.
- **Прямой пересечение с tier1:** tier1 (SkillEvaluator/skillspector) мерял статические проверки (schema/security/PII/license/quality-грейды) — 5 failers прошли 9/9 checks но «Publication eligibility: Incomplete» (harness-предупреждения про openclaw/opencode/pi roots + OW-COMPACT description>220). Теперь добавился **поведенческий** слой: 4/5 failers подтверждают lift, nvidia показывает over-trigger цену.

## 3. Что меряет харнес (для отчёта родителю)

- **Вход:** папка скиллов; каждый = каталог с `SKILL.md` (YAML frontmatter: name/description обязательны, strict-валидация по agentskills.io) + опционально `evals/evals.json` (`skill_name`, `evals[]: id/prompt/expected_output/assertions/files`) + `references/*.md` (в системный промпт), `scripts/`, `assets/`.
- **Формат evals.json:** `{skill_name, evals:[{id, name, prompt, expected_output, assertions[], files[], tool_assertions[], params}]}`. `expected_output` без assertions авто-промоутится в assertion. **Наш nvidia evals.json был в стороннем формате** (top-level array, `question/expected_behavior/ground_truth`) — сконвертирован 1:1 (18 кейсов).
- **Запуск:** `node dist/cli.js <root> --baseline --target <model> --judge <model> --base-url <url> --api-key-env <env> [--include glob] [--eval-id id] [--concurrency N] [--layout flat|iteration] [--strict] [--no-report] [--log-format pretty|jsonl|silent]`. CLI-флагиOverride'ят YAML-конфиг. OpenAI-compatible: POST `/chat/completions`, retries=2, backoff 1.5s.
- **Judge:** отдельный строгий промпт («Require concrete evidence for every PASS; Do not give the benefit of the doubt»), system «You are a strict JSON-only evaluator», ответ — `{"assertion_results":[{text,passed,evidence}], summary}`; fail-closed при unparseable.
- **Артефакты:** `workspace/<skill>/eval-<slug>/{with,without}_skill/{outputs/, grading.json, timing.json, prompts.json}` + `<skill>/benchmark.json` (run_summary: pass_rate/time/tokens mean+stddev + delta) + опциональный HTML-отчёт.

## 4. Корпусные наблюдения (162 скилла)

- Scan: 163 SKILL.md в `~/.hermes/skills` (162 + reports не считались; срез родителя: 162 = SKILL.md default-профиля — сходится).
- **Единственный скилл с `evals/evals.json` в корпусе — nvidia-skill-finder** (18 кейсов, NVIDIA-формат). Остальные 161 — без evals: харнес их пропускает (hasEvals=false → skip). Т.е. **корпусное покрытие evals ≈ 1/162**; волна доработки = авторинг evals.json под ключевые скиллы (процедура тривиальна: prompt + assertions из тела SKILL.md, как сделано для 4 failers здесь).
- tier1-failers прогнаны через `--strict`-совместимый путь: discovery нашёл все 5 (frontmatter валиден у всех; rag-retrieval-calibration имеет лишние поля version/category — strict это не ломает, т.к. валидируются только name/description/compatibility).

## 5. Ограничения прогона (честно)

1. **Target = judge = одна модель** (qwen4-35b-basalt-v6-repair). Self-grading bias возможен; README рекомендует judge сильнее target. Митигация в будущем: judge = облако (по согласию оператора) или отдельная модель.
2. **Один shot, нет tool-loop** — каталожные/discovery-assertions nvidia почти мёртвы (см. §2). Кастомный Provider с tool-loop — остаток.
3. **13 authored evals — мои, не золотой стандарт** (выведены из tel SKILL.md; nvidia — из его родного evals.json, сконвертирован 1:1). Pass-rate по ним — оценка «скилл помогает модели следовать своей же инструкции», не внешний бенчмарк.
4. **concurrency 1** (один GPU-слот) — 62 мин wall; при 4 — ~4× быстрее.
5. HTML-отчёт не генерировался (`--no-report`); генерируется `--report` из тех же артефактов.

## 6. HANDOFF

**Вердикт: APPLY** — харнес рабочий (build из source, CLI, A/B, judge, артефакты), лицензия MIT dual-source ✅, lmstudio-провайдер совместим без правок кода. Корпусное применение: nvidia-skill-finder уже имеет evals (сконвертирован), 4 failers получили authored evals, все 5 подтверждают положительный lift (3 → 1.000 with_skill), nvidia демонстрирует over-trigger цену на neg-кейсах.

**HANDOFF-факты (для вставки в fact_store, entity = cto / skills-eval-wave39):**

1. `agent-skills-eval` (darkrishabh, MIT dual-source: gh api spdx + raw LICENSE, 830★, v0.1.1) — APPLY. A/B-харнес скиллов: with_skill vs without_skill + LLM-judge. Путь: `~/hermes-agent/cache/agent-skills-eval` (clone + dist/ собран).
2. CLI-рецепт: `node dist/cli.js <root> --baseline --target qwen4-35b-basalt-v6-repair --judge qwen4-35b-basalt-v6-repair --base-url http://127.0.0.1:9292/v1 --api-key-env OPENAI_API_KEY --concurrency 1 --layout flat --no-report --log-format jsonl`. Работает с lmstudio без кодовых правок (OpenAI-compatible).
3. Метрики wave-39: assertions 70/104 ws vs 54/104 wo (lift +0.154). Per-skill: anti-slop 1.000/0.625 (+0.375), arch-deepening 1.000/0.875, nvidia 0.572/0.453, proactive 1.000/0.889, rag-cal 1.000/0.889. 234 694 токена, ~34 мин model-time, 56 eval-end.
4. nvidia-skill-finder: evals.json в корпусе = NVIDIA-формат (top-level array, question/expected_behavior) → конвертирован в `{skill_name, evals[]}` (18 кейсов). Pos 0.43 vs 0.20 wo; neg 0.87 vs 1.00 wo (over-trigger, 2 neg-регрессии). ~половина fail-полосы — каталожные assertions, невыполнимые без tool-loop.
5. Корпус: 163 SKILL.md (162 срез), evals.json имеет ровно 1 скилл (nvidia). Покрытие evals ≈ 1/162 — волна авторинга evals под ключевые скиллы.
6. tier1-failers (SkillEvaluator) прошли 9/9 checks, «Publication eligibility: Incomplete» из-за harness-предупреждений (openclaw/opencode/pi roots, OW-COMPACT desc>220) — поведенческий lift закрыт отдельно этим прогоном: 4/5 подтверждён.
7. LM Studio из песочницы: `/v1/models` ок, chat-probe PONG ok; первая загрузка модели ~41 с, decode ~127 tok/s.

**Остат (DEFER-хвосты):**

- [ ] Авторинг evals.json для ключевых скиллов корпуса (процедура: prompt+assertions из SKILL.md; 5 failers сделаны как образец).
- [ ] Judge-модель сильнее target (облако по согласию) — снятие self-grading bias.
- [ ] Custom Provider с tool-loop для discovery/catalog-assertions (nvidia-тип кейсов).
- [ ] HTML-отчёт: `--report` из wave39-артефактов (дешёво, один флаг).
- [ ] conURRENCY 4 при следующем прогоне (4× быстрее; GPU-слот один, но eval'ы независимы).
- [ ] nvidia over-trigger:neg-assertions «Does not recommend any NVIDIA skill» — пересмотр формулировок (aside разрешён скиллом, judge строже).

## 7. Пути артефактов

- Отчёт: `~/hermes-agent/cache/reports/skills-eval-wave39-2026-12-21.md` (этот файл)
- Result JSON: `~/hermes-agent/cache/reports/wave39-result.json`
- Per-skill deltas: `~/hermes-agent/cache/reports/wave39-deltas.json`
- Per-eval таблица: `~/hermes-agent/cache/reports/wave39-per-eval.json`
- Полный workspace (gradings, outputs, events.jsonl, corpus5): `~/hermes-agent/cache/reports/wave39-workspace.tar.gz` (554 KB)
- Clone + build: `~/hermes-agent/cache/agent-skills-eval/`
- Worktree-копия: `~/hermes-agent/.worktrees/subagent-sa-0-ea538cce/skills-eval/` (corpus5 + json) и `.eval-workspace/` ( wave39, events)
- tier1-отчёт (вход): `~/.hermes/skills/reports/tier1-wave38/summary.tsv` + per-skill .json/.err