"""The LCM debt gate + depth guidance (adopt3-hermes-lcm, S-package T1/T2).

T1 — debt gate (LCM engine.py:6451-6474 adaptation): a committed compaction is a prompt-cache break.
The fork's per-turn ``TurnCompactionGuard`` already scores no-progress re-read cycles (strikes,
#163542); the adaptation strengthens that ledger instead of duplicating it: every committed break
(elective or provider-proven overflow) opens a debt ledger, and the next break is allowed only once
new tool-output debt has been earned — or, like the paused guard, when the request plus its output
reserve no longer fits the window. The no-progress count also survives the turn boundary
(``TurnCompactionGuard.seeded``): a carried strike is paid by the first progress cycle, or becomes
a pause on the first no-progress cycle.

T2 — depth guidance (LCM escalation.py:424-428 / engine.py:6604-6615 adaptation): the flat
iterative summary re-summarizes everything at one granularity. The prompt rule gives each age band
its own granularity: Recent (specific), Session Arc (outcomes), Durable (exact, never dropped for
age). It belongs to the iterative-update prompt only; a fresh summary keeps its concrete-first
instruction.

Unit-level guard/prompt tests; the pre-API gate test drives the real ``run_preflight_compression``.
The real-agent cross-turn behaviour is covered by ``tests/agent/test_turn_compaction_livelock_guard.py``
(``test_six_file_working_set_finishes_and_next_turn_starts_unpaused``: a carried strike must not
pause a turn whose first cycle makes progress).
"""

from __future__ import annotations

from types import SimpleNamespace

from agent.compaction.turn.preflight_flow import (
    PAUSE_STRIKES,
    PreflightGateVerdict,
    TurnCompactionGuard,
    run_preflight_compression,
)


class _Warnings:
    def __init__(self) -> None:
        self.warnings: list[str] = []

    def _emit_warning(self, message: str) -> None:
        self.warnings.append(message)


def _fits(_agent, _tokens) -> bool:
    return True


def _debt_open_guard(*, monkeypatch, fits=_fits) -> tuple[TurnCompactionGuard, _Warnings]:
    """A guard whose one scored cycle was a re-read: strike 1, no progress, ledger open.

    The cycle is scored from a re-read (the lines were already seen in the preceding unscored
    round), so the no-progress path is what the gate sees — not a first-sighting progress cycle.
    """
    guard = TurnCompactionGuard()
    host = _Warnings()
    rows = [{"role": "tool", "tool_call_id": "c1", "content": "STALE" * 20}]
    guard.observe_tool_rows(rows)  # first sighting: novel
    guard.note_compaction(host, elective=True)  # progress cycle: resets the ledger
    guard.observe_tool_rows(rows)  # re-read: no new debt this cycle
    guard.note_compaction(host, elective=True)  # no-progress cycle -> the break is a re-read
    monkeypatch.setattr("agent.compaction.persistence.locks.request_fits_with_output_reserve", fits)
    return guard, host


# --- T1: the debt gate on the guard ----------------------------------------------------------------


def test_committed_break_opens_the_debt_gate(monkeypatch):
    guard, host = _debt_open_guard(monkeypatch=monkeypatch)
    assert guard.strikes == 1 and not guard.paused
    assert guard.admits_skip(host, 12_000) is True


def test_debt_gate_skip_requires_the_request_to_fit_the_window(monkeypatch):
    """Same safety net as the paused guard: past the window a clipping provider must not answer
    from a silently truncated prompt, so the gate admits the compaction instead of the skip."""
    guard, host = _debt_open_guard(monkeypatch=monkeypatch, fits=lambda _agent, _tokens: False)
    assert guard.admits_skip(host, 12_000) is False


def test_novel_tool_output_pays_the_debt(monkeypatch):
    guard, host = _debt_open_guard(monkeypatch=monkeypatch)
    guard.observe_tool_rows([{"role": "tool", "tool_call_id": "c2", "content": "FRESH" * 30}])
    assert guard.admits_skip(host, 12_000) is False


def test_committed_overflow_break_opens_the_debt_gate_without_a_strike(monkeypatch):
    """A provider-proven overflow recovery is never a re-read strike (the guard's pinned contract),
    but it is a cache break: it opens the ledger without burning a strike."""
    guard = TurnCompactionGuard()
    host = _Warnings()
    guard.observe_tool_rows([{"role": "tool", "tool_call_id": "c1", "content": "STALE" * 20}])
    guard.note_compaction(host, elective=False, committed=True)
    assert guard.strikes == 0 and not guard.paused
    monkeypatch.setattr("agent.compaction.persistence.locks.request_fits_with_output_reserve", _fits)
    assert guard.admits_skip(host, 12_000) is True


def test_debt_gate_fallthrough_at_the_pre_api_gate(monkeypatch):
    """The real pre-API gate: over threshold, no growth, ledger open and the request fits ->
    ``fallthrough`` (sent uncompressed), not a second cache break in the same debt cycle."""
    calls: list[dict] = []

    def _compress(msgs, sys_msg, **kw):
        calls.append(kw)
        return ([{"role": "user", "content": "summary"}, {"role": "user", "content": "a"}], sys_msg)

    compressor = SimpleNamespace(
        should_compress=lambda *_a, **_k: True, threshold_tokens=10_000, context_length=64_000,
    )
    agent = SimpleNamespace(
        compression_enabled=True, model="m", context_compressor=compressor, _compress_context=_compress,
        _emit_status=lambda _m: None, _interrupt_requested=False, _last_compression_skipped_due_to_lock=False,
        _last_compression_blocked_transiently=False, _last_compression_timed_out=False, max_tokens=None,
        _compression_feasibility_checked=False, _compression_feasibility_route=None,
        _persist_session=lambda *_a, **_k: None, iteration_budget=SimpleNamespace(refund=lambda: None),
        _emit_warning=lambda _m: None,
    )
    msgs = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]
    verdict = PreflightGateVerdict(
        action="", pending_moa_prepared_request=None, messages=msgs, active_system_prompt="sys",
        conversation_history=list(msgs), api_call_count=1, compression_attempts=0, final_response=None,
        failed=False, _turn_exit_reason=None, _compression_timeout_exhausted=False,
        _preflight_compression_blocked=False, _provider_overflow_recovery_pending=False,
        _last_preflight_pressure=None,
    )
    guard, _host = _debt_open_guard(monkeypatch=monkeypatch)
    out = run_preflight_compression(
        agent, verdict, compressor=compressor, request_pressure_tokens=12_000,
        provider_overflow_preflight=False, defer_preflight=lambda _t: False, moa_prepared_request=None,
        system_message="sys", user_message="a", max_compression_attempts=3, effective_task_id="t",
        turn_compaction_guard=guard,
    )
    assert (out.action, len(calls)) == ("fallthrough", 0)


# --- T1: the debt ledger survives the turn boundary -------------------------------------------------


def _first_cycle_strike(guard: TurnCompactionGuard, host: _Warnings) -> None:
    """One no-progress cycle: lines under the novelty floor, re-reads dominating the total."""
    rows = [{"role": "tool", "tool_call_id": "c1", "content": "STALE" * 6}]
    guard.observe_tool_rows(rows)
    guard.observe_tool_rows(rows)
    guard.observe_tool_rows(rows)
    guard.note_compaction(host, elective=True)


def test_carried_strike_is_seeded_and_pauses_on_the_first_no_progress_cycle():
    agent = SimpleNamespace(_turn_compaction_strike_carry=1)
    guard = TurnCompactionGuard.seeded(agent)
    assert guard.strikes == 1 and not guard.paused
    host = _Warnings()
    _first_cycle_strike(guard, host)
    assert guard.strikes == PAUSE_STRIKES and guard.paused
    assert len(host.warnings) == 1


def test_progress_clears_the_carried_strike():
    agent = SimpleNamespace(_turn_compaction_strike_carry=1)
    guard = TurnCompactionGuard.seeded(agent)
    assert guard.strikes == 1
    guard.observe_tool_rows([{"role": "tool", "tool_call_id": "c1", "content": "FRESH" * 30}])
    # The carry is written back onto the scored agent, so it is the note's host here (the
    # progress path never warns).
    guard.note_compaction(agent, elective=True)
    assert guard.strikes == 0 and not guard.paused
    assert agent._turn_compaction_strike_carry == 0


def test_carried_strike_is_capped_one_short_of_a_pause():
    guard = TurnCompactionGuard.seeded(SimpleNamespace(_turn_compaction_strike_carry=5))
    assert guard.strikes == PAUSE_STRIKES - 1 and not guard.paused


def test_fresh_agent_seeds_an_unpaused_guard():
    guard = TurnCompactionGuard.seeded(SimpleNamespace())
    assert guard.strikes == 0 and not guard.paused


# --- T2: depth guidance in the iterative summary prompt ----------------------------------------------


def _compressor():
    from agent.compaction.context_compressor import ContextCompressor

    return ContextCompressor(
        model="test/model", threshold_percent=0.85, protect_first_n=1, protect_last_n=1,
        quiet_mode=True, config_context_length=100_000,
    )


def test_iterative_prompt_carries_depth_guidance():
    from agent.compaction.summary import DEPTH_GUIDANCE_RULE

    iterative = _compressor()
    iterative._previous_summary = "## Goal\nolder arc"
    system = iterative._build_summary_prompt("new turns", 4_000, None, "", True)[0]["content"]
    assert DEPTH_GUIDANCE_RULE in system
    for band in ("RECENT", "SESSION ARC", "DURABLE"):
        assert band in system

    fresh = _compressor()
    system2 = fresh._build_summary_prompt("turns", 4_000, None, "", True)[0]["content"]
    assert DEPTH_GUIDANCE_RULE not in system2