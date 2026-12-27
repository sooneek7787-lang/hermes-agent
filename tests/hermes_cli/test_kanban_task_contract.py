"""Task-contract gate: a ready card without a ``## TASK CONTRACT`` section is
routed to ``triage`` by the dispatcher instead of spawning an open-ended
"explore everything" worker (sysplan gap #2).

Covers the pure check (:func:`has_task_contract`) and the ready-lane gate
routing, event, and dry-run behaviour through ``dispatch_once``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from hermes_cli import kanban_db as kb
from hermes_cli import kanban_db_connect as kbc
from hermes_cli import kanban_db_dispatch as kbd
from hermes_cli.kanban_task_contract import has_task_contract

CONTRACT = """## TASK CONTRACT
- OUTPUT: /home/soonnek/.hermes/cache/reports/out.md
- ACCEPTANCE: file exists and has >= 3 sections
- BRIEF: repo at ~/hermes-agent; venv at .venv
"""


@pytest.fixture
def kanban_home(tmp_path, monkeypatch):
    home = tmp_path / ".hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    kb.init_db()
    return home


def _ready(conn, task_id):
    conn.execute(
        "UPDATE tasks SET status = 'ready', claim_lock = NULL WHERE id = ?",
        (task_id,),
    )
    conn.commit()


@pytest.fixture
def contract_gate_on(monkeypatch):
    """The gate is config-gated (``kanban.task_contract_gate``, default off —
    the 100+ contract-less create_task fixtures across the suite must keep
    spawning); the dispatcher tests turn it on explicitly."""
    monkeypatch.setattr(kbd, "task_contract_gate_enabled", lambda: True)


class TestHasTaskContract:
    def test_full_contract(self):
        assert has_task_contract("goal text\n\n" + CONTRACT)

    def test_no_marker(self):
        assert not has_task_contract("do everything you find")

    def test_marker_without_fields(self):
        assert not has_task_contract("## TASK CONTRACT\nTBD\n")

    def test_missing_acceptance(self):
        assert not has_task_contract("## TASK CONTRACT\n- OUTPUT: /tmp/a.md\n")

    def test_empty_output_value_with_no_continuation(self):
        assert not has_task_contract(
            "## TASK CONTRACT\n- OUTPUT:\n- ACCEPTANCE: ok\n"
        )

    def test_multiline_values(self):
        body = "## TASK CONTRACT\n- OUTPUT:\n  /tmp/a.md\n- ACCEPTANCE:\n  - x\n"
        assert has_task_contract(body)

    def test_none_body(self):
        assert not has_task_contract(None)

    def test_empty_body(self):
        assert not has_task_contract("")

    def test_labels_after_next_heading_do_not_count(self):
        # The next top-level heading ends the contract section; labels after it
        # are outside and must not satisfy the gate.
        assert not has_task_contract("## TASK CONTRACT\n## OTHER\n- OUTPUT: fake\n- ACCEPTANCE: fake\n")

    def test_decomposed_child_exempt(self):
        # A contract-less body passes when the caller reports decomposer
        # lineage (from_decompose_of): the LLM wrote the brief, and gating
        # these children bounced them to triage for re-decomposition forever.
        assert has_task_contract("do the thing", decomposed_child=True)
        assert has_task_contract(None, decomposed_child=True)

    def test_decomposed_child_flag_default_off(self):
        # Without the flag the contract-less body still fails (no regression
        # for ordinary cards).
        assert not has_task_contract("do the thing")


class TestDispatcherContractGate:
    def test_gate_default_off(self, kanban_home):
        # Isolated home with no config: the gate is off unless the operator
        # enables ``kanban.task_contract_gate``.
        assert kbd.task_contract_gate_enabled() is False

    def test_contractless_ready_card_routed_to_triage(
        self, kanban_home, all_assignees_spawnable, contract_gate_on
    ):
        conn = kbc.connect()
        try:
            contracted = kb.create_task(
                conn, title="c", assignee="alice", body=CONTRACT)
            contractless = kb.create_task(
                conn, title="w", assignee="alice", body="explore everything")
            _ready(conn, contracted)
            _ready(conn, contractless)
            result = kbd.dispatch_once(
                conn, spawn_fn=lambda *a, **k: 4242,
                max_spawn=4, max_in_progress=4,
            )
            assert contractless in result.skipped_contract_missing
            assert (contracted, "alice", ) == (result.spawned[0][0], result.spawned[0][1])
            row = conn.execute(
                "SELECT status FROM tasks WHERE id = ?", (contractless,)
            ).fetchone()
            assert row["status"] == "triage"
            ev = conn.execute(
                "SELECT kind FROM task_events WHERE task_id = ? AND kind = 'contract_missing'",
                (contractless,),
            ).fetchone()
            assert ev is not None
            # The contracted card was claimed and spawned, not triaged.
            row = conn.execute(
                "SELECT status FROM tasks WHERE id = ?", (contracted,)
            ).fetchone()
            assert row["status"] == "running"
        finally:
            conn.close()

    def test_dry_run_records_without_writing(
        self, kanban_home, all_assignees_spawnable, contract_gate_on
    ):
        conn = kbc.connect()
        try:
            contractless = kb.create_task(
                conn, title="w", assignee="alice", body="explore everything")
            _ready(conn, contractless)
            result = kbd.dispatch_once(
                conn, spawn_fn=lambda *a, **k: 4242, dry_run=True,
                max_spawn=4, max_in_progress=4,
            )
            assert contractless in result.skipped_contract_missing
            row = conn.execute(
                "SELECT status FROM tasks WHERE id = ?", (contractless,)
            ).fetchone()
            assert row["status"] == "ready"
        finally:
            conn.close()