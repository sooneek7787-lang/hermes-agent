# Wave-42 / lane sa-3: observability/eval-зона — adoption-board (reconstructed)

**Дата:** 2026-12-22 · **Статус:** RECONSTRUCTED — ребёнок упёрся в лимит итераций (TRUNCATED,
exit_reason=max_iterations, 3223с), отчёт не записан. Board восстановлен родителем из транскрипта
`deleg_b94dcc04/task-1.log` + messages state.db (сессия 20261222_043034_3849ff). Все метаданные
(stars, spdx_id, raw LICENSE, HEAD_SHA) — живые данные ребёнка, не перепроверены заново.

## Board (15 кандидатов → 5 APPLY / 7 DEFER / 2 REJECT / 1 ALREADY-COVERED)

| # | Repo | Stars | License (2 источника) | Зона | Вердикт |
|---|------|-------|----------------------|------|---------|
| 1 | VasiHemanth/tokentelemetry | 396 | MIT / MIT ✓ | token-телеметрия, **Hermes-native** | **APPLY S** — дашборд поверх существующего OTel file-sink (wave-14) |
| 2 | mikehasa/agentacct | 752 | MIT / MIT ✓ | cost/task dashboard | **APPLY M** — разбор задач: tools/files/tests/tokens |
| 3 | TeleAI-UAGI/telemem | 498 | Apache-2.0 / Apache ✓ | mem0 drop-in, semantic dedup | **APPLY S** — dedup-идея для memory_consolidation |
| 4 | cognisrun/mnemory | 291 | NOASSERTION / Apache (raw) | memory + ANTI_INJECTION_PREAMBLE | **APPLY S** — sanitize-преамбула + dedup-промпты |
| 5 | Siddhant-K-code/distill | 202 | MIT / MIT ✓ | write-time dedup, hierarchical decay, ~12ms, no LLM | **APPLY S** — decay-формулы для fact_store |
| 6 | activeing123/mcptoon | 453 | Apache-2.0 / Apache ✓ | MCP schema -99.2% | DEFER — wave-36 пилот уже есть; идея bake.py |
| 7 | openlit/openlit | 3175 | Apache-2.0 / Apache ✓ | OTel observability | DEFER — тяжёлый слой |
| 8 | asadani/tool-attention | 34 | MIT / MIT ✓ | lazy schema loading (arXiv 2604.21816) | DEFER — идея; wave-10 de-weight уже есть |
| 9 | Thomaszhou22/self-refine-skill | 13 | MIT / MIT ✓ | self-refine цикл | DEFER |
| 10 | travisjneuman/.claude | 119 | MIT / MIT ✓ | toolkit 183 skills | DEFER — donor |
| 11 | seed-forge/harness-ai-kit | 27 | Apache-2.0 / Apache ✓ | asset package manager | DEFER |
| 12 | SKZL-AI/tscg | 24 | MIT / MIT ✓ | deterministic tool-schema compilation | DEFER — идея для tool-schema бюджета |
| 13 | akshay5995/agent-skill-evals | 3 | MIT / MIT ✓ | promptfoo skill evals | ALREADY-COVERED — wave-41 evals + promptfoo |
| 14 | natea/harness-eval | 16 | none / нет файла | framework eval | **REJECT** — лицензия отсутствует |
| 15 | mcp-crush | ? | 404 (owner-path ошибка ребёнка) | — | **REJECT/перезапуск** — неверный путь `mcp-crush/kanchingyg/mcp-crush` |

## Head SHA (якоря ребёнка)

tokentelemetry 097160e5 · agentacct 03f1dd80 · mcptoon 40862b52 · openlit c5e46fec ·
tool-attention cd0905b8 · telemem ca66122c · mnemory 6b6903d6 · distill 2417e00d ·
self-refine 620cb9b6 · agent-skill-evals c6c91646 · .claude 71a6dd46 · harness-ai-kit 43d6a659 ·
harness-eval 28339554

## Urok TRUNCATED

Ребёнок потратил итерации на的环境-диагностику (browser_exec/execute_code блокированы в
unattended-сессии → работа через terminal) и URL-энкодинг пробелов. Brief детей обязан включать
известные ограничения песочницы (уже в скилле —reinforcement).
