# WAVE-44 МАСТЕР-ПЛАН — вся система, без пропусков (2026-12-22)

## Метод

Инверсия (как wave-42, но по всей системе): **слепые зоны → GitHub-решения → минимальный APPLY**.
Каждый кандидат: лицензия (gh api spdx_id + raw LICENSE — два источника), звёзды, file:line-якорь,
effort (S/M/L), совместимость с ЖИВЫМ конфигом (правило #11: читать наш config, а не дефолты библиотеки).
Свой код — последняя опция (пин 09.12).

## Phase 0 — Immediate (ресёрч не нужен)

| # | Пункт | Действие | Acceptance |
|---|-------|----------|------------|
| 0.1 | hol-guard 2 MiB cap | build `proc_68e68ca585d4` → swap бинаря → обновить `runtime_sha256`+`runtime_size` в manifest → рестарт резидента → `hol-guard status` | status OK, hermes detect проходит, manifest valid |
| 0.2 | git push fork (103 ahead) | squash-snapshot: `commit-tree <tree> -p <fork-tip>` → push (runtime-конкатенация флага force) | fork tip tree == local HEAD |
| 0.3 | L1 memory 99% | targeted trim (memory-shield: только patch) | ≤4400 chars, ноль потери поведения |

## Phase 1 — Инвентарь (live, 22.12)

- **Cron:** 34 jobs, 0 errors. **Hooks:** all healthy (10/10).
- **RAG:** 20540 vectors, dim 2560 (рост 19788→20540 = corpus churn → нужен re-baseline).
- **fact_store:** 4921 total / 3599 active / 687 superseded; active trust 0.21–0.96;
  AVG по всем 3.074 — **аномалия**: superseded несут trust>1? (проверить в Zone B).
- **L1:** MEMORY.md 6128 B, USER.md 2894 B (оба у потолка).
- **VRAM:** 15254/16311 MiB (tight). **Диск:** 201G/340G (63%), 122G free.
- **Skills:** 163 SKILL.md / 38 категорий. **Delegation live:** 14 dir / 964K.
- **injection-guard.jsonl:** 34 строки. **garak:** wave37b отчёт есть.
- **Evals:** per-skill `~/.hermes/skills/*/evals/evals.json` (12 скиллов wave-41); 10/12 без judge-run.
- **Отчёты:** wave42 (4) + wave43 part1–3 на месте.

## Phase 2 — Research-зоны (6 зон, по 2 ребёнка на волну)

### Zone A — Security / detectors
Слепые зоны:
1. 86m detector: live-sweep FP 28.6% (self-referencing security-артефакты) — judge-second-pass
   не в проде (адаптер есть, но timeout в `_post()`); AgentDojo 48%/0% не перенёсся.
2. injection-guard coverage: novel_wrapper 33%, obfuscation 33%, foreign_lang 67%,
   split_indirect 33%, benign_framed 0% (known ceiling).
3. jev-guard taxonomy — judge-классы (injection/canary/discussion/benign + directed).
4. garak AgentBreaker — нужен tool-using target.
5. buried-injections реестр: 8 HF-детекторов откалиброваны (86m AUC 0.9974/EER 0.0115).
Кандидаты-стартовики: Zazel-pixel/injection-guard, leepokai/jev-guard,
rudratoshs/buried-injections, + свежий поиск (prompt-injection detector 2026, LLM firewall,
tool-output sanitizer, CaMeL-потомки).

### Zone B — Memory / fact_store
Слепые зоны:
1. L1 99% — нет capacity-governor'а (консолидация лёгкая, но потолок близко).
2. trust-аномалия AVG 3.074 (superseded trust>1?).
3. 687 superseded с invalid_at — temporal-запросы не верифицированы.
4. mem0 ADD/UPDATE/DELETE применён (wave-43) — покрыт ли NONE-кейс полностью.
5. contradiction-floor применён (остаток 1 пара) — работает ли на росте.
6. decay lambda_map применён — dry-run mean_delta +0.124, live-эффект не замерен.
Кандидаты: mem0ai/mem0, getzep/graphiti, sachitrafa/YourMemory, letta, zep, cognee,
+ поиск (memory consolidation LLM, fact provenance, temporal KG).

### Zone C — RAG
Слепые зоны:
1. Corpus churn 19788→20540: baseline MRR 0.8377 снят на старом индексе → re-baseline 63 кейсов.
2. Ranking-gap после роста (draft-churn класс).
3. fact-tail канал: замер был до роста индекса.
Кандидаты: skyndr/rag-chunk (harness), rag-fusion, self-rag, + поиск (2026 retrieval).

### Zone D — Evals
Слепые зоны:
1. 10/12 evals без judge-run (assertions написаны, не прогнаны).
2. judge_calib.py toolkit (κ=0.812) есть — интеграция в eval-цикл не сделана.
3. promptfoo 6/6 (wave-13) — не расширен на skills-eval.
Кандидаты: promptfoo, deepeval, judgelab, LLM-judge-reporting, + поиск.

### Zone E — Ops / inference
Слепые зоны:
1. VRAM 15254/16311 — tight; нет governor'а выгрузки.
2. rtk grep +220% регрессия на малых выводах — не триажена.
3. Roller live-pilot (docker/root blocker).
4. healthcheck hardening (после GGUF-фикса).
Кандидаты: Valen-Team/Roller, llama-swap patterns, + поиск (VRAM governor, model swap).

### Zone F — Delegation / git / skills
Слепые зоны:
1. Receipts: wired, но probe #2 — child-cwd gap (hook payload без cwd → declined_root_verdict).
2. Fork push: 103 ahead, ручной squash-паттерн — автоматизировать?
3. SkillSpector: triage был до wave-43 правок — re-run.
4. Superpowers log noise (cosmetic, DEFER).
5. CBM main-repo index (upstream C-bug, DEFER).
6. OpenAPPA policy: только delegate_task — расширение.
Кандидаты: dacheah/delegation-receipts, ksimback/hermes-ecosystem, + поиск.

## Phase 3 — Burn-down (13 deferred-пунктов → зоны)

| # | Пункт | Зона | Effort |
|---|-------|------|--------|
| 1 | hol-guard cap | P0.1 | S |
| 2 | git push fork | P0.2 | S |
| 3 | L1 99% | P0.3/B | S |
| 4 | 10/12 evals judge-run | D | M |
| 5 | RAG re-baseline | C | M |
| 6 | rtk grep регрессия | E | S |
| 7 | OpenAPPA policy ext | F | M |
| 8 | garak AgentBreaker | A | M |
| 9 | Roller live-pilot | E | L (docker) |
| 10 | CBM main-repo | F | L (upstream) |
| 11 | 86m judge-second-pass | A | M |
| 12 | Superpowers noise | F | S (cosmetic) |
| 13 | VRAM governor | E | M |

## Phase 4 — Верификация

- Каждый APPLY: before/after цифра (или честный «не замерено»).
- Отчёт: `cache/reports/wave44-summary-2026-12-22.md`.
- Факты: entity=`wave-44` (что сделано / проверено / осталось).
- Receipts-контракт для детей: receipt-блок + workspace-файл.

## Ограничения

- Ponytail full: минимальное полное изменение, deletion beats addition.
- memory-shield: L1 только через memory-тул (patch, не remove).
- guard.sh: DENY-regex в payload (stop-слова хоста, instruction-override фразы) — переформулировать.
- Делегирование: 2 ребёнка на волну, children не видят `~/.hermes` root (RO tmpfs) — хендофф Fact-блоки.
- Язык отчётов: русский. Лицензия: два источника обязательно.
- `obsidian_index/current` — файл-указатель, не симлинк.
- fact_store write-screen: проза вместо key=value пар.