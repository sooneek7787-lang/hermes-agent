"""Session observation index — the claude-mem continuity pattern (wave23 APPLY-B).

claude-mem: hooks lift a session's tool-calls, an observer distills them into short
observations, and the NEXT session starts with a compact index of those observations
(SQLite + FTS5 hybrid search there; recency/importance top-k here — FTS is not needed
for a bounded index). Our minimal port, stdlib only:

* ``record_session_observations`` / ``record_observations_for_session`` — at the session
  boundary (``ContextCompressor.on_session_end``) mechanically distill the transcript
  (first user request + tools used, no LLM round-trip) and write observation rows into
  ``memory_store.db``'s existing ``facts`` table (``category='observation'``,
  ``tags='session:<id>'``), deduplicated per session. Reusing ``facts`` keeps trust,
  nightly consolidation for free; the decay gate (t_ec126075) writes ``decay_rate=0.0``
  — observations are events: retrieval bumps the count but never decays trust.
* ``build_start_index`` / ``session_start_index_part`` — at the next session's start the
  volatile system-prompt tier carries a compact top-k index of previous sessions'
  observations, so the agent starts with distilled context instead of a manual recall.

Fail-soft everywhere: a missing store or a broken row yields an empty index, never an
exception — the prompt builder and the session boundary must not go down for memory.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Mapping, Sequence

__all__ = [
    "OBSERVATION_CATEGORY",
    "DEFAULT_TOP_K",
    "MAX_OBS_CHARS",
    "INDEX_BUDGET_CHARS",
    "session_tag",
    "default_db_path",
    "observations_from_transcript",
    "record_session_observations",
    "record_observations_for_session",
    "build_start_index",
    "session_start_index_part",
]

OBSERVATION_CATEGORY = "observation"
DEFAULT_TOP_K = 8            # observations in the start index
MAX_OBS_CHARS = 160          # one observation line in the index
INDEX_BUDGET_CHARS = 2400    # whole block budget (~600 tokens at 4 chars/token)
_OBS_CONTENT_MAX = 500       # stored observation length cap


def session_tag(session_id: Any) -> str:
    """The ``tags`` value binding an observation row to its session."""
    return f"session:{session_id}"


def default_db_path() -> Path:
    """``memory_store.db`` under the Hermes home (same resolution as rag-fact-feed)."""
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home()) / "memory_store.db"
    except Exception:
        return Path.home() / ".hermes" / "memory_store.db"


def _message_text(message: Mapping[str, Any]) -> str:
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [p.get("text", "") for p in content if isinstance(p, Mapping) and p.get("type") == "text"]
        return "\n".join(t for t in parts if isinstance(t, str))
    return ""


def observations_from_transcript(messages: Sequence[Mapping[str, Any]] | None, *, max_observations: int = 4) -> list[str]:
    """Mechanical LLM-free distillation of a transcript into short observations.

    Two observations per session, enough for the next session to orient: the first user
    request (truncated) and the ordered set of tools the session used. A caller with an
    observer agent (claude-mem style) passes its distilled list straight to
    :func:`record_session_observations` instead.
    """
    observations: list[str] = []
    tools_seen: list[str] = []
    for message in messages or []:
        if not isinstance(message, Mapping):
            continue
        role = message.get("role")
        if role == "user" and len(observations) < max_observations:
            text = " ".join(_message_text(message).split())
            if text:
                observations.append("Запрос сессии: " + text[:MAX_OBS_CHARS])
        elif role == "assistant":
            for call in message.get("tool_calls") or []:
                if not isinstance(call, Mapping):
                    continue
                function = call.get("function")
                name = function.get("name") if isinstance(function, Mapping) else None
                if isinstance(name, str) and name and name not in tools_seen:
                    tools_seen.append(name)
    if tools_seen:
        observations.append("Инструменты сессии: " + ", ".join(tools_seen[:12]))
    return observations[:max_observations]


def record_session_observations(db_path: str | Path, session_id: Any, observations: Sequence[str]) -> int:
    """Write observation rows into ``facts``; returns how many were inserted.

    Exact duplicates within the same session (same ``tags`` and ``content``) are skipped,
    so a repeated session boundary does not multiply rows. A missing store or an unwritable
    database returns 0 — recording never raises into the caller's session boundary.
    """
    if not observations or session_id is None or session_id == "":
        return 0
    tag = session_tag(session_id)
    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
    except Exception:
        return 0
    try:
        # Data-level gate (t_ec126075): observation — событие, не декейдит.
        # bump_retrieval: count++ но trust стабилен (decay_rate=0.0); контраст
        # 0.7→0.7 (obs) vs 0.7→0.6998 (control 0.001). Legacy-схема без колонки
        # decay_rate → plain INSERT (декейдит дефолтом колонки 0.001).
        has_decay = "decay_rate" in {row[1] for row in conn.execute("PRAGMA table_info(facts)")}
        existing = {row[0] for row in conn.execute(
            "SELECT content FROM facts WHERE category = ? AND tags = ?", (OBSERVATION_CATEGORY, tag))}
        inserted = 0
        for observation in observations:
            text = str(observation).strip()
            if not text or text in existing:
                continue
            if has_decay:
                conn.execute("INSERT INTO facts(content, category, tags, decay_rate) VALUES (?, ?, ?, 0.0)",
                             (text[:_OBS_CONTENT_MAX], OBSERVATION_CATEGORY, tag))
            else:
                conn.execute("INSERT INTO facts(content, category, tags) VALUES (?, ?, ?)",
                             (text[:_OBS_CONTENT_MAX], OBSERVATION_CATEGORY, tag))
            existing.add(text)
            inserted += 1
        conn.commit()
        return inserted
    except Exception:
        return 0
    finally:
        conn.close()


def record_observations_for_session(session_id: Any, messages: Sequence[Mapping[str, Any]] | None, *,
                                     db_path: str | Path | None = None, max_observations: int = 4) -> int:
    """Session-boundary wiring helper: distill the transcript mechanically and record it."""
    try:
        observations = observations_from_transcript(messages, max_observations=max_observations)
        if not observations:
            return 0
        return record_session_observations(db_path or default_db_path(), session_id, observations)
    except Exception:
        return 0


def build_start_index(db_path: str | Path, *, top_k: int = DEFAULT_TOP_K, exclude_session: Any = None,
                      max_chars_per_obs: int = MAX_OBS_CHARS, budget_chars: int = INDEX_BUDGET_CHARS) -> str:
    """The compact index block for the next session's start; ``""`` when there is nothing.

    Active observation facts ordered by importance (``helpful_count + retrieval_count``)
    then recency, truncated per line and capped as a whole — a bounded prompt block, not
    a recall dump. ``exclude_session`` keeps the session being recorded out of its own index.
    """
    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
    except Exception:
        return ""
    rows: list[str] = []
    try:
        sql = ("SELECT content FROM facts WHERE category = ? AND state = 'active' AND superseded_by IS NULL")
        params: list[Any] = [OBSERVATION_CATEGORY]
        if exclude_session is not None and exclude_session != "":
            sql += " AND tags <> ?"
            params.append(session_tag(exclude_session))
        sql += " ORDER BY (COALESCE(helpful_count, 0) + COALESCE(retrieval_count, 0)) DESC, updated_at DESC LIMIT ?"
        params.append(max(1, int(top_k)))
        rows = [str(row[0]) for row in conn.execute(sql, params)]
    except Exception:
        rows = []
    finally:
        conn.close()
    lines: list[str] = []
    used = 0
    for content in rows:
        text = " ".join(content.split())[:max_chars_per_obs]
        if not text:
            continue
        line = f"- {text}"
        if used + len(line) > budget_chars:
            break
        used += len(line) + 1
        lines.append(line)
    if not lines:
        return ""
    return "## Индекс наблюдений предыдущих сессий\n" + "\n".join(lines)


def session_start_index_part(agent: Any) -> str:
    """The volatile-tier system-prompt part carrying the index; ``""`` when empty.

    Fail-soft by design: any agent stub, missing store or broken row yields ``""`` so the
    prompt builder never goes down for memory. The current session's own observations are
    excluded — the index describes PREVIOUS sessions only.
    """
    try:
        session_id = getattr(agent, "session_id", None)
        db_path = getattr(agent, "_observation_db_path", None) or default_db_path()
        return build_start_index(db_path, exclude_session=session_id)
    except Exception:
        return ""
