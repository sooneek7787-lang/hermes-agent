"""Unit tests for the session observation index (claude-mem pattern, wave23 APPLY-B).

Covers the acceptance criteria of the adoption board: (1) after a session boundary the
store holds observation rows; (2) the next session's start builds a compact top-k index
of previous sessions' observations without a manual recall. Plus dedupe, budget,
exclusion and fail-soft behaviour.
"""

from __future__ import annotations

import sqlite3

import pytest

from agent.observation_index import (
    DEFAULT_TOP_K,
    INDEX_BUDGET_CHARS,
    MAX_OBS_CHARS,
    OBSERVATION_CATEGORY,
    build_start_index,
    default_db_path,
    observations_from_transcript,
    record_observations_for_session,
    record_session_observations,
    session_start_index_part,
    session_tag,
)

_FACTS_SCHEMA = """
CREATE TABLE facts (
    fact_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    content         TEXT NOT NULL,
    category        TEXT DEFAULT 'general',
    tags            TEXT DEFAULT '',
    trust_score     REAL DEFAULT 0.5,
    retrieval_count INTEGER DEFAULT 0,
    helpful_count   INTEGER DEFAULT 0,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    source          TEXT DEFAULT '',
    state           TEXT DEFAULT 'active',
    superseded_by   INTEGER,
    decay_rate      REAL DEFAULT 0.001
)
"""

# Legacy-схема без колонки decay_rate (pre-migration базы) — fallback-ветка INSERT.
_LEGACY_FACTS_SCHEMA = """
CREATE TABLE facts (
    fact_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    content         TEXT NOT NULL,
    category        TEXT DEFAULT 'general',
    tags            TEXT DEFAULT '',
    trust_score     REAL DEFAULT 0.5,
    retrieval_count INTEGER DEFAULT 0,
    helpful_count   INTEGER DEFAULT 0,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    source          TEXT DEFAULT '',
    state           TEXT DEFAULT 'active',
    superseded_by   INTEGER
)
"""


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "memory_store.db"
    conn = sqlite3.connect(path)
    conn.execute(_FACTS_SCHEMA)
    conn.commit()
    conn.close()
    return path


def _rows(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT content, category, tags FROM facts").fetchall()
    finally:
        conn.close()


def test_session_tag_format():
    assert session_tag("abc-123") == "session:abc-123"


def test_default_db_path_points_at_memory_store():
    assert default_db_path().name == "memory_store.db"


def test_record_writes_observation_rows(db_path):
    inserted = record_session_observations(db_path, "s1", ["наблюдение A", "наблюдение B"])
    assert inserted == 2
    rows = _rows(db_path)
    assert len(rows) == 2
    for content, category, tags in rows:
        assert category == OBSERVATION_CATEGORY
        assert tags == "session:s1"
        assert content


def test_record_dedupes_within_session(db_path):
    record_session_observations(db_path, "s1", ["дубликат"])
    second = record_session_observations(db_path, "s1", ["дубликат", "новое"])
    assert second == 1
    assert len(_rows(db_path)) == 2


def test_record_empty_inputs_insert_nothing(db_path):
    assert record_session_observations(db_path, "s1", []) == 0
    assert record_session_observations(db_path, None, ["x"]) == 0
    assert record_session_observations(db_path, "", ["x"]) == 0
    assert _rows(db_path) == []


def test_record_missing_db_is_failsoft(tmp_path):
    assert record_session_observations(tmp_path / "nope.db", "s1", ["x"]) == 0


def test_transcript_distillation_extracts_request_and_tools():
    messages = [
        {"role": "user", "content": "Проведи wave23: observation-index и microsandbox-вердикт."},
        {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "terminal"}},
            {"function": {"name": "read_file"}},
            {"function": {"name": "terminal"}},
        ]},
        {"role": "user", "content": "второй запрос"},
    ]
    observations = observations_from_transcript(messages)
    assert any(o.startswith("Запрос сессии:") and "wave23" in o for o in observations)
    tools_obs = [o for o in observations if o.startswith("Инструменты сессии:")]
    assert len(tools_obs) == 1
    assert "terminal" in tools_obs[0] and "read_file" in tools_obs[0]
    # the repeated tool call does not duplicate the name
    assert tools_obs[0].count("terminal") == 1


def test_transcript_distillation_empty_for_empty_transcript():
    assert observations_from_transcript([]) == []
    assert observations_from_transcript(None) == []


def test_record_observations_for_session_end_to_end(db_path):
    messages = [
        {"role": "user", "content": "первый запрос сессии"},
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "terminal"}}]},
    ]
    inserted = record_observations_for_session("s1", messages, db_path=db_path)
    assert inserted >= 1
    rows = _rows(db_path)
    assert all(category == OBSERVATION_CATEGORY and tags == "session:s1" for _, category, tags in rows)


def test_index_returns_top_k_excluding_current_session(db_path):
    record_session_observations(db_path, "old", [f"старое наблюдение {i}" for i in range(5)])
    record_session_observations(db_path, "current", ["текущее наблюдение"])
    index = build_start_index(db_path, top_k=DEFAULT_TOP_K, exclude_session="current")
    assert index.startswith("## Индекс наблюдений предыдущих сессий")
    lines = [line for line in index.splitlines() if line.startswith("- ")]
    assert 0 < len(lines) <= DEFAULT_TOP_K
    assert all("текущее наблюдение" not in line for line in lines)
    assert any("старое наблюдение" in line for line in lines)


def test_index_without_exclusion_includes_every_session(db_path):
    record_session_observations(db_path, "s1", ["наблюдение s1"])
    record_session_observations(db_path, "s2", ["наблюдение s2"])
    index = build_start_index(db_path)
    assert "наблюдение s1" in index and "наблюдение s2" in index


def test_index_empty_store_returns_empty_string(db_path):
    assert build_start_index(db_path) == ""


def test_index_missing_db_returns_empty_string(tmp_path):
    assert build_start_index(tmp_path / "nope.db") == ""


def test_index_respects_top_k(db_path):
    record_session_observations(db_path, "s1", [f"obs {i}" for i in range(20)])
    index = build_start_index(db_path, top_k=3)
    lines = [line for line in index.splitlines() if line.startswith("- ")]
    assert len(lines) == 3


def test_index_orders_by_importance_then_recency(db_path):
    record_session_observations(db_path, "s1", ["низкий", "высокий"])
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE facts SET helpful_count = 5 WHERE content = 'высокий'")
    conn.commit()
    conn.close()
    index = build_start_index(db_path, top_k=2)
    lines = [line for line in index.splitlines() if line.startswith("- ")]
    assert lines[0].endswith("высокий")


def test_index_budget_caps_the_block(db_path):
    record_session_observations(db_path, "s1", [f"obs {i} " + "x" * 400 for i in range(30)])
    index = build_start_index(db_path, top_k=30)
    assert len(index) <= INDEX_BUDGET_CHARS + len("## Индекс наблюдений предыдущих сессий") + 1
    for line in index.splitlines():
        if line.startswith("- "):
            assert len(line) <= MAX_OBS_CHARS + 2


def test_index_skips_withdrawn_and_superseded(db_path):
    record_session_observations(db_path, "s1", ["живое", "похищенное"])
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE facts SET state = 'withdrawn' WHERE content = 'похищенное'")
    conn.commit()
    conn.close()
    index = build_start_index(db_path, top_k=10)
    assert "живое" in index and "похищенное" not in index


def test_session_start_part_failsoft_on_stub_agent():
    class _Stub:
        session_id = "s1"

    part = session_start_index_part(_Stub())  # default db missing in a fresh sandbox
    assert isinstance(part, str)
    assert part == "" or part.startswith("## Индекс наблюдений")


def test_session_start_part_uses_agent_db_override(tmp_path):
    db_path = tmp_path / "memory_store.db"
    conn = sqlite3.connect(db_path)
    conn.execute(_FACTS_SCHEMA)
    conn.commit()
    conn.close()
    record_session_observations(db_path, "prev", ["прошлые наблюдения"])

    class _Stub:
        session_id = "current"
        _observation_db_path = db_path

    part = session_start_index_part(_Stub())
    assert "прошлые наблюдения" in part


def test_context_compressor_session_end_records_observations(db_path, monkeypatch):
    """The real session-boundary wiring: on_session_end records the transcript's observations."""
    from agent.compaction import context_compressor as cc_module
    from agent import observation_index

    monkeypatch.setattr(observation_index, "default_db_path", lambda: db_path)
    compressor = cc_module.ContextCompressor.__new__(cc_module.ContextCompressor)
    # on_session_end's own body touches compaction state; stub the two calls it makes first.
    compressor._save_prepared_summary = lambda: None
    compressor._reset_session_compaction_state = lambda: None
    messages = [
        {"role": "user", "content": "запрос для записи"},
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "terminal"}}]},
    ]
    compressor.on_session_end("s9", messages)
    rows = _rows(db_path)
    assert rows, "on_session_end must record observation rows"
    assert all(tags == "session:s9" for _, _, tags in rows)


def test_record_sets_decay_rate_zero_gate(db_path):
    """t_ec126075 data-level gate: observation — событие, не декейдит (decay_rate=0.0).

    bump_retrieval: count++ но trust стабилен (контраст 0.7→0.7 obs vs 0.7→0.6998 control).
    """
    record_session_observations(db_path, "gate-sess", [
        "Запрос сессии: gate A",
        "Инструменты сессии: gate B",
    ])
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT decay_rate FROM facts WHERE category = ?", (OBSERVATION_CATEGORY,)).fetchall()
    finally:
        conn.close()
    assert len(rows) == 2
    assert all(r[0] == 0.0 for r in rows), f"gate: decay_rate must be 0.0, got {rows}"


def test_record_legacy_schema_without_decay_rate_falls_back(tmp_path):
    """Legacy-схема без колонки decay_rate → plain INSERT, без исключения (fail-soft)."""
    legacy = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy)
    conn.executescript(_LEGACY_FACTS_SCHEMA)
    conn.commit()
    conn.close()
    count = record_session_observations(legacy, "legacy-sess", ["Запрос сессии: legacy"])
    assert count == 1
    conn = sqlite3.connect(legacy)
    try:
        rows = conn.execute("SELECT content, category FROM facts").fetchall()
    finally:
        conn.close()
    assert rows == [("Запрос сессии: legacy", OBSERVATION_CATEGORY)]
