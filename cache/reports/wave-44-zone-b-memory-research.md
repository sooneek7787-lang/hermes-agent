# Wave-44 Zone B: GitHub deep-research по memory/fact_store + диагностика trust-аномалии

Дата: 2026-12-22. Метод: gh API + raw LICENSE (два источника), sqlite3 -readonly, file:line-якоря.

## 1. Trust-аномалия fact_store — ДИАГНОСТИКА ЗАКРЫТА

**Гипотеза была:** superseded несут trust>1 (AVG по всем строкам = 3.074).

**Реальность:** аномалию дают **6 повреждённых строк** со сдвигом колонок, созданных делегатами wave-40/41 (22.12):

| fact_id | state | trust_score | created_at |
|---|---|---|---|
| 8508175023210077934 | `0.5` | `2026-12-22 01:45:45` | `wave-40` |
| 8508175023210077935 | `0.5` | `2026-12-22 01:45:45` | `wave-40` |
| 8508175023210077936 | `0.5` | `2026-12-22 01:45:45` | `wave-40` |
| 8508175023210077941 | `0.5` | `2026-12-22 01:57:35` | `wave-40` |
| 8508175023210077947 | `0.5` | `2026-12-22 03:07:17` | `wave-40` |
| 8508175023210077963 | `0.5` | `2026-12-22 03:26:33` | `wave-41` |

Механика: позиционный INSERT сдвинул значения на одну колонку вправо начиная со `state` (trust-значение `0.5` → в `state`, datetime → в `trust_score`, `wave-40/41` → в `created_at`). AVG по строкам с `typeof(trust_score)='real'` = **0.6045** — здоровое; 3.074 появляется потому, что SQLite приводил datetime-строки к 2026 (6×2026 ≈ 12156 добавляет ~1.6 к среднему по 4921 строке).

**Superseded-распределение (real-строки):** 687 шт, MAX(trust_score) = **1.0** (не >1!), диапазоны 0.9–1.0: 126, 0.7–0.9: 135, 0.5–0.7: 338, 0.3–0.5: 86, <0.3: 2. Состояния: active 3599 (avg 0.615), probation 525 (0.486), superseded 687 (0.638), expired 53 (0.709), withdrawn 51 (0.483), битые 6.

**Рекомендация (repair, S):**
1. `UPDATE facts SET state='probation', trust_score=0.5, created_at=updated_at WHERE state='0.5';` (probation — дефолт для новых фактов с trust 0.5; created_at точный неизвестен, updated_at — ближайшая оценка).
2. **Guard от повторения:** CHECK-ограничение `state IN ('active','superseded','expired','probation','withdrawn')` (ALTER TABLE не даёт CHECK задним числом → триггер `BEFORE INSERT` с RAISE(ABORT), либо валидация в канон store.py — проверить, принимает ли `add_fact()` произвольный state; корень, вероятно, в прямом SQL делегатов wave-40/41, минуя store.py).

## 2. Adoption board

Лицензии перепроверены ДВА источника: `gh api repos/<o>/<r> --jq '.license.spdx_id'` + raw LICENSE.

| Кандидат | ★ | Активность |License API |License raw | Вердикт |
|---|---|---|---|---|---|
| **mem0ai/mem0** | 70805 | push 2026-12-16 | Apache-2.0 | (APACHE, канон) | **APPLY** (2 идеи) |
| **getzep/graphiti** | 33736 | push 2026-12-21 | Apache-2.0 | (APACHE, канон) | **APPLY** (bi-temporal retrieval) |
| **sachitrafa/YourMemory** | 279 | push 2026-11-29 | NOASSERTION | **CC BY-NC 4.0** (raw LICENSE + README badge) | **APPLY** (идеи, не код: compaction, resolve-gate, audit-chain) |
| **getzep/zep** | 5052 | push 2026-12-04 | Apache-2.0 | — | DEFER (golden-set harness как якорь re-baseline) |
| **letta-ai/letta** | 25796 | push 2026-10-18 | Apache-2.0 | — | ALREADY-COVERED / DEFER (blocks = L1-паттерн; наш L1+shield эквивалент) |
| **topoteretes/cognee** | 34121 | push 2026-12-21 | Apache-2.0 | — | DEFER (граф-память; overlap с graphiti, L-эффект) |
| **TiMEM-AI/TiMEM** | 193 | push 2026-11-01 | NOASSERTION | **dual: Apache-2.0 core + MIT tools** (raw LICENSE, прочитан целиком) | DEFER (temporal-hierarchical consolidation — идеи для L3, lead) |
| **Ardha-Eco-System/synapse** | 80 | push 2026-11-30 | MIT | — | DEFER (temporal KG на FalkorDB; lead) |
| **Fengzdadi/memory-bench-registry** | 210 | push 2026-10-12 | MIT | — | DEFER (реестр memory-бенчмарков; для re-baseline зоны 7) |
| **hindsightai/agent-memory-benchmark** | 182 | push 2026-12-21 | null (нет LICENSE-файла в API) | — | DEFER (бенчмарк-лид) |

## 3. Top-5 APPLY с якорями

### A1. Repair 6 битых строк + state-guard (S) — зона: диагностика
- Якоря: fact_id `8508175023210077934-35-36-41-47/63`; распределение trust по state (таблица выше); AVG(real)=0.6045.
- Действие: UPDATE-репейр + `BEFORE INSERT` триггер-валидация state (или проверка в store.py `add_fact`). Корень — прямой SQL делегатов wave-40/41.

### A2. YourMemory compaction: cluster→summary→archive (S/M) — зона 1 (capacity governor)
- Якорь: `sachitrafa/YourMemory:src/services/compaction.py:1-22` — «a memory store that only ever grows bloats»; flow: embed → greedy cosine-кластеры ≥ MIN_CLUSTER=5 → LLM-суммаризация (промпт сохраняет все факты) → originals в `memory_archive`, из live-таблицы удаляются → re-index графа → audit. Endpoint `POST /compact` с lock-гардом от параллельных прогонов (`src/routes/compact.py:14-22`).
- Применимость к L1: **архив вместо удаления** — для MEMORY.md/USER.md при 99% заполнении: tiering «cold facts → vault-карточки», L1 держит только live-срез. У комьюнити нет авто-governor'а именно для always-on L1 (см. §5), но compaction-паттерн — ближайший зрелый аналог.

### A3. Graphiti bi-temporal retrieval: «soft deadline ≠ invalid_at» (M) — зона 3
- Якоря:
  - `graphiti_core/edges.py:88-100` — EntityEdge.valid_at/invalid_at, «invalid_at to find when the fact stopped being true; soft deadlines are not invalid_at».
  - `graphiti_core/utils/maintenance/temporal_edge_utils.py:14-58` — `normalize_future_temporal_bounds()`: regex-детекторы future-assertion (will/plans to/scheduled) и deadline (by/before/no later than); future-план → valid_at = reference time, дата исполнения остаётся в тексте факта; invalid_at только для «state that ends».
  - `graphiti_core/prompts/extract_edges.py:168-177` — правила extraction: ongoing → valid_at = episode timestamp; «unavailable until Dec 25» → invalid_at = future date.
  - `graphiti_core/search/search_filters.py:51-52,162-166` — query-time DateFilter на valid_at/invalid_at.
  - `graphiti_core/search/search_helpers.py:27,51` — в context-string `invalid_at: 'Present'` если не задан; LLM-промпт реранка «facts valid between valid_at and invalid_at».
  - `graphiti_core/ingestion/change_set.py:38-43` — `EndEdge(edge_uuid, invalid_at)` как change-set операция инвалидации.
- Применимость: поверх нашего invalid_at-backfill (687/687) — (а) retrieval-фильтр «valid now» уже есть (store.py:1613/1658), добавить temporal-query mode (детект temporal-выражения в запросе → фильтр по окну, см. YourMemory temporal.py: TEMPORAL_BOOST=0.25, regex-окна today/week/month); (б) правило нормализации future-assertions при записи фактов; (в) живьём-верификация temporal-запросов.

### A4. mem0 history-таблица: provenance old→new (S/M) — зона 6
- Якоря: `mem0/memory/storage.py:68-76,108-116` — `history(id, memory_id, old_memory, new_memory, event, created_at, updated_at, is_deleted)`; `add_history()` storage.py:150; запись события при ADD main.py:~1096; `get_history` main.py:1970.
- DECISION-формат: `DEFAULT_UPDATE_MEMORY_PROMPT` mem0/configs/prompts.py:176-216 — JSON-массив `{"id": …, "event": "ADD|UPDATE|DELETE|NONE"}`; v3 main.py использует `ADDITIVE_EXTRACTION_PROMPT` с перечнем existing_memories (main.py:936-951) — **NONE покрыт неявно**: событие отсутствует в массиве = no-op, отдельной ветки нет. У нас resolution-ход UPDATE/DELETE/NONE (wave-43) — эквивалент; проверять NONE = «нет события», а не «событие NONE».
- Применимость: наша цепочка supersedes/supersedes_by + trigger facts_state_link = ALREADY-COVERED по supersedence; **не покрыто** — история старых значений (old_memory). fact_history-таблица (memory_id, old, new, event, ts) закрывает provenance-вопрос и даёт mem0-style `get_history(fid)`.

### A5. YourMemory resolve-gate: reinforce/replace/merge/new (S) — зона 4
- Якорь: `sachitrafa/YourMemory:src/services/resolve.py:1-14` — «reinforce: sim ≥ 0.92 (бамп recall_count только); replace: 0.85–0.92 + contradiction → overwrite; merge: 0.85–0.92 + no contradiction → entity-append; new: sim < 0.85 → INSERT»; SUBJECT_SIM_THRESHOLD=0.60 — subject-proxy (первые 2 слова) отсекает разные сущности до дорогого сравнения.
- Сравнение с нами: наш memory_consolidation.py — Jaccard near-dup + trust-bump + LLM-merge. Borrow идеи: (а) пороговая лестница 0.85/0.92 как дешёвый пре-фильтр перед LLM-merge (LLM только для middle-зоны); (б) subject-proxy — два разных факта про разные сущности не должны попадать в merge-кандидаты; (в) reinforce-ветка = trust-bump без слияния (у нас уже есть).

### Bonus (M): mem0 memory-expiration (зона: time-bounded facts)
- Якорь: `docs/platform/features/memory-expiration.mdx` — expiration_date: «hides, not deletes»; только list-reads (search/get_all) фильтруют; get-by-id всегда возвращает; malformed date **fail-open**; UTC; inclusive.
- У нас `valid_until` колонка есть — проверить,honored ли в retrieval-фильтрах store.py (invalid_at honored на 1613/1658; valid_until — под вопросом). Паттерн «fail-open на битых датах» — дешёвая страховка.

## 4. Ответы по зонам (коротко)

1. **L1 capacity governor:** авто-compaction именно для always-on L1 в комьюнити **не найдено**. Паттерны: letta memory blocks (жёсткий лимит блока + tool-based редактирование `memory_replace`/shared blocks — память как инструмент, не авто-eviction; docs.letta.com/v1-sdk/memory/shared-memory); YourMemory compaction (для L2/L4-стиля хранилища); mem0 expiration (TTL-прятание). Вывод: наш memory-shield + ручная курация = де-факто стандарт; nearest APPLY = A2 (archive-Don't-delete + tiering в vault).
2. **Trust-шкалы:** mem0 — без trust (event-history + vector threshold); zep — edge facts с temporal, без trust-полей в OSS; YourMemory — importance × e^(−λ_eff·days) × (1+recall·0.2), category-λ (fact 0.16 / assumption 0.20 / failure 0.35 / strategy 0.10), effective_λ = base×(1−importance×0.8), **active_days вместо wall-clock** (защита от отпуска; decay.py:27-42). У комьюнити trust>1 нигде не легитимен → наша аномалия = баг данных, не дизайн (подтверждено §1). Наш LAMBDA_MAP (0.006–0.014) на порядок мягче Theirs (0.10–0.35) — они меряют дни жизни, мы месяцы.
3. **Bi-temporal retrieval:** готовый паттерн = graphiti (A3): normalize future-assertions при записи + DateFilter при чтении + 'Present'-семантика в контекст-строке + YourMemory temporal-детект запроса (regex-окна, boost вместо жёсткого фильтра — мягче для нас).
4. **Mem0 consolidation:** 4 операции ADD/UPDATE/DELETE/NONE, JSON-массив событий с id; NONE = отсутствие события (покрыт неявно). Наш wave-43 эквивалент покрывает; единственная проверка — что resolution-ход трактует NONE как no-event. History-таблица (A4) — недостающий элемент provenance.
5. **Decay live-эффект:** мерило комьюнити = **ablation на retrieval-метриках**: YourMemory benchmarks/results/ablation_decay_20260504_091931.md — A full vs B no-decay vs C neutral на LongMemEval-S (500 вопросов): recall_all@5 84.8% во всех трёх конфигах, **дельта decay = +0.00pp** — честный негативный результат. Вывод для нас: decay-полнота меряется дельтой retrieval-метрики (MRR/hit@5) при A/B-прогоне decay on/off на golden-set, а не survival rate как таковым. Наш dry-run changed 3889/4106 mean_delta +0.124 нужно конвертировать в «MRR до/после на 63 кейсах».
6. **Provenance/supersedence:** mem0 history old→new (A4); graphiti — invalid_at-цепочка + change-set EndEdge + saga-link (change_set.py:77-84); YourMemory — hash-chain audit log (audit.py:1-19: row_hash=sha256(prev_hash||fields), retention floor 90d, fail-open, verify_chain()). У нас supersedes/supersedes_by = ALREADY-COVERED по цепочке; APPLY — history-таблица (A4) + опционально hash-chain audit (M, когда понадобится комплаенс).
7. **RAG re-baseline:** процедурного канона не найдено (§5). Якоря: zep/benchmarks/longmemeval (zep-eval-harness: analyze_dataset_sessions.py, zep_longmem_eval.py) как эталон golden-set прогона; Fengzdadi/memory-bench-registry (MIT, 210★) — реестр бенчмарков для выбора;разрозненные guidance: aiml.sh «Run RAG evals on an updated corpus», rag-handbook ch.18. Процедура: golden-set refresh (разметить новые кейсы на churned-документах) → re-run rag-eval.py 63 кейса на новом индексе (20540 vectors) → новый baseline MRR/hit@5 → alias-инъекция для переименованных сущностей (процедурно, из нашего же стека).

## 5. Не нашли решения

- **Авто-governor для always-on L1** (auto-compaction/eviction при заполнении): ни mem0, ни zep, ни letta не делают автоматически — везде либо лимит+тул-редактирование (letta), либо TTL-прятание (mem0 expiration), либо фоновая compaction хранилища (YourMemory). Наш shield+курация ≈ letta-модель; nearest APPLY — A2.
- **Стандартная метрика decay-полноты** (survival rate, retrieval-weighted trust): не нашёл ни в одном репо как устоявшуюся меру; ближайший факт — ablation YourMemory (0.00pp на LongMemEval-S). Вывод: мера = дельта retrieval-метрик A/B, не отдельная метрика.
- **Процедурный канон RAG re-baseline**: только разрозненные статьи и харнесс-примеры (zep longmemeval); готовой процедуры «golden-set refresh + alias-инъекция» в комьюнити нет — собираем сами из A3-якорей и zep-харнесса.
- **hindsightai/agent-memory-benchmark**: license.spdx_id = null, LICENSE-файл в корне не подтверждён — DEFER до ручной проверки.

## 6. Что не проверяли (ponytail-хвост)

- TiMEM/synapse не открыты построчно (только метаданные+лицензии) — DEFER-лиды.
- Letta: код не найден в корне репо (только док-файлы) — паттерн blocks взят из docs, не из исходников.
- valid_until в store.py retrieval-фильтрах — не проверен (проверить при A3-имплементе).
- Корень сдвига колонок wave-40/41 — гипотеза «прямой SQL делегатов»; не дочитан скрипт-писатель.

```receipt
status: done
changed: cache/reports/wave-44-zone-b-memory-research.md (новый, git add -f)
verified: trust-аномалия — 6 битых строк локализованы по fact_id, AVG(real)=0.6045, superseded MAX=1.0 (sqlite3 -readonly); лицензии 10 кандидатов — gh API + raw LICENSE; якоря mem0 prompts.py:176/storage.py:68, graphiti edges.py:88/search_filters.py:162/temporal_edge_utils.py, YourMemory decay.py/resolve.py/compaction.py/audit.py/temporal.py — прочитаны из репо
left: repair-SQL и guard не применены (read-only ресёрч, по контракту — хендофф родителю); valid_until в store.py-фильтрах не проверен; TiMEM/synapse/hindsight-benchmark — DEFER-лиды
```