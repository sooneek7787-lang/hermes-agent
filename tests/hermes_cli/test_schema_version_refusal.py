"""Schema-version refusal when a store opens (T4, adoption #3 hermes-lcm).

A ``state.db`` stamped ABOVE this build's ``SCHEMA_VERSION`` was written by a
newer Hermes. The open must refuse with ``SchemaVersionTooNew`` — a typed,
operator-routed permanent error — instead of migrating backwards over it or
opening it silently. Adopted rule: hermes-lcm ``refuse_schema_version_too_new``
(db_bootstrap.py:238) applied at ``persistence/sqlite/_schema.py::_init_schema``.
"""

from __future__ import annotations

import sqlite3

import pytest

from persistence import SchemaVersionTooNew
from persistence.sqlite._schema_ddl import SCHEMA_VERSION
from persistence_assembly import open_persistence, profile_scope, store_location


def _stamp_schema_version(path, version: int) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute("UPDATE schema_version SET version = ?", (version,))
        conn.commit()
    finally:
        conn.close()


def _read_schema_version(path) -> int:
    conn = sqlite3.connect(path)
    try:
        row = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
    finally:
        conn.close()
    return row[0]


def _prepare_store_path(home):
    """Open a fresh store once, close it, and return its file path."""
    store = open_persistence(profile_scope(home=home), eager=True)
    path = store_location(store.scope)
    store.close()
    return path


def test_store_stamped_newer_refuses_open(tmp_path):
    home = tmp_path / "home"
    path = _prepare_store_path(home)
    _stamp_schema_version(path, SCHEMA_VERSION + 1)

    with pytest.raises(SchemaVersionTooNew) as exc_info:
        open_persistence(profile_scope(home=home), eager=True)

    text = str(exc_info.value)
    assert str(SCHEMA_VERSION + 1) in text
    assert str(SCHEMA_VERSION) in text
    assert "hermes update" in text


def test_store_stamped_at_current_version_still_opens(tmp_path):
    home = tmp_path / "home"
    path = _prepare_store_path(home)
    _stamp_schema_version(path, SCHEMA_VERSION)

    store = open_persistence(profile_scope(home=home), eager=True)
    assert store_location(store.scope) == path
    store.close()


def test_lagging_store_migrates_up_and_is_not_refused(tmp_path):
    home = tmp_path / "home"
    path = _prepare_store_path(home)
    _stamp_schema_version(path, SCHEMA_VERSION - 1)

    store = open_persistence(profile_scope(home=home), eager=True)
    store.close()

    # The lagging open migrates the stamp up; refusal is only for the newer direction.
    assert _read_schema_version(path) == SCHEMA_VERSION