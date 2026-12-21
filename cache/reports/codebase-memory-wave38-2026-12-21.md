# Wave-38 APPLY #1: DeusData/codebase-memory-mcp — FINAL

Дата: 21.12.2026 · Репозиторий: ~/hermes-agent · Вердикт: **APPLY (частичный)**

## Вердикт

| Пункт | Статус |
|---|---|
| License (dual-source) | OK MIT (spdx + raw LICENSE) |
| Сборка (pure-C, bwrap RLIMIT_AS=256MB) | OK 110,285,272 B, mimalloc ON (prod-конфиг) |
| Крэш N1 publish-стадия | **ИСПРАВЛЕН** (inline-fallback), tiny_py зелёный 0.58с |
| mimalloc-ветка | закрыта — виновником discover_rc=-1 был исчезнувший cache/agent |
| Индексация 1 файл | OK tiny_py 0.58с; agent-hooks 17 файлов -> 181 nodes/480 edges 0.37с |
| MCP stdio smoke | OK initialize 0.28с, 17 tools, search_graph/get_architecture по 0.01с |
| Полноразмерная индексация (agent/ 578, whole 32,603) | WARN **DEFER** — upstream-баг usages-пути (крэш N2) |
| Hermes-путь live (config MCP-блок) | не включался — вердикт родителя после замера |

## Крэш N1 (publish) — ИСПРАВЛЕН

- Backtrace: cbm_pipeline_run_staged -> publish_generation_impl -> cbm_gbuf_dump_to_sqlite -> cbm_writer_finalize -> parallel_sort_indexes -> cbm_thread_join -> pthread_join -> SEGV (si_addr=0x21813503e7, детерминированный garbage).
- Root cause: internal/cbm/sqlite_writer.c:2102-2115 parallel_sort_indexes — cbm_thread_create без rc-проверки, nt++ пре-инкремент. RLIMIT_AS=256MB отказывает до 11 потокам x 8MB stack -> st[nt] не инициализирован -> join мусора.
- Фикс: rc-check + inline-fallback sort_worker(&job) при отказе.
- Примечание: первоначальная гипотеза mimalloc thread-heap purge опровергнута A/B (ON/OFF одинаково; CBM_MEM_GLOBAL_OVERRIDE compile-time prod_mimalloc.o -DMI_OVERRIDE=1 -DMI_MALLOC_OVERRIDE=1, POSIX-wrap переменная мёртвая; питуллы defined() истинно при =0 -> нужен -U).

## Крэш N2 (usages-пасс) — DEFER, диагноз до функции

- Трассировка (23 frames, addr=0x420, детерминирован, 1w и 4w одинаково):
  parallel.extract -> extract_worker -> cbm_extract_file_ex_with_tests -> cbm_extract_unified_scoped -> handle_usages -> reset_occurrence_cursor -> ts_tree_cursor_reset_to -> memcpy (0xd53277) -> SEGV 0x420.
- CBM_DISABLE_LSP_CROSS=1 (upstream escape-hatch #340/#344) — не помогает -> крэш в per-file LSP-пути extract.
- Бисект: agent/ 578 -> N=86 OK, N=88 крэш; pruning.py/refs.py поодиночке и парой OK -> комбинаторный (кросс-символьное разрешение LSP при ~86+87 файлах).
- Механика: extract_unified.c:3433-3437 — TSTreeCursor стек-курсор, occurrence_cursor = ts_tree_cursor_copy(&cursor), handle_usages на 3536, delete на 3586. Fault — memcpy path-стек курсора; current_cursor->path = 0x418 (мусор) -> курсор освобождён/переиспользован во время walk (LSP-путь) либо ноды из чужого освобождённого LSP-дерева (py_lsp.c:8286/8383 ts_tree_delete(tree) при owns_tree).
- Попытка фикса: двойной guard в reset_occurrence_cursor (tree-identity + liveness) — не сработал (guard проходит, мусор в internal path).
- Фикс-кандидат: guard/пересоздание курсоров после LSP-резолва в cbm_extract_unified_scoped; либо поиск free-сайта курсора в диапазоне 3437-3586.

## MCP stdio smoke (хост, 21.12 вечер)

- initialize 0.28с; serverInfo codebase-memory-mcp dev, proto 2024-11-05.
- tools/list: 17 tools — index_repository, search_graph, query_graph, trace_path, get_code_snippet, get_file_outline, get_graph_schema, compare_graphs, get_architecture, search_code, list_projects, delete_project, index_status, check_index_coverage, detect_changes, manage_adr, ingest_traces.
- index_repository(~/.hermes/agent-hooks): 0.37с, 17 файлов, 181 nodes / 480 edges, not_indexed=0 skipped=0.
- search_graph("injection guard adapter", BM25): 0.01с, 51 результатов, топ — реальные функции адаптера (dogfood).
- get_architecture: 0.01с, 10 labels (Variable 89, Function 49, File 14, Module 14, Class 5, Method 5, EnvVar 2...), 8 edge-типов (DEFINES 246, CALLS 107, USAGE 60, WRITES 48...).
- Клиент: ~/.hermes/cache/scratch/wave38-cbm-smoke/mcp_smoke.py.

## Цифры

- Бинарь: 110,285,272 B (vs release 352MB — rodata 295MB не исполняется под RLIMIT_AS=256MB), VA ~105MB.
- CLI: list_projects 0.34с; index tiny_py 0.58с (до фикса — крэш 0.82с).
- Discovery whole repo: 28,466 файлов/614ms; structure: 29,768 nodes / 29,720 edges / 87ms.
- Песочница: RLIMIT_AS 256MB hard, RLIMIT_CPU 30s hard (будущая стена на large-index), 20 ядер.
- Цель whole repo: 32,603 файлов (14427 py / 5448 ts / 3391 yaml / 2936 md); agent/ = 578.

## Артефакты

- Worktree subagent-sa-1-92302eda: cache/codebase-memory-mcp-main/build/c/codebase-memory-mcp (бинарь, 3 патча: WAVE38 trace, sqlite_writer inline-fallback, extract_usages guard'ы — безвредны, недостаточны); cache/linkcmd.txt; cache/cbm-data/ (БД + 7 трейс-логов); cache/agent/ (578 восстановленных).
- Smoke-клиент: ~/.hermes/cache/scratch/wave38-cbm-smoke/mcp_smoke.py.
- Трейсы/бисект: cache/probe_p{1..578}, all_files.txt.

## Остатки (wave-39)

1. usages-фикс (guard после LSP-резолва) -> agent/ полный прогон + замеры -> whole repo.
2. Hermes-путь live: config.yaml MCP-блок (stdio) + skill; install --clients проверить на hermes-токен (Hermes — нативный client surface 1/48).
3. RLIMIT_CPU hard=30s — снять в песочнице перед large-index.
4. Token-оценка graph vs grep (qualitative) — после п.2.
5. Commit бинаря/патчей (110MB — решить: release-путь vs LFS vs только патчи).

## Источники

- api.github.com/repos/DeusData/codebase-memory-mcp (spdx MIT) + raw LICENSE «Copyright (c) 2025 DeusData».
- README.md (125,980B); docs/INDEX_RESOURCE_LIMITS.md; Makefile:678-681,712-713; mem.c:55-75.
- Transcripts: ~/.hermes/cache/delegation/live/deleg_39dfae63/task-1.log, deleg_39603370/task-0.log.
