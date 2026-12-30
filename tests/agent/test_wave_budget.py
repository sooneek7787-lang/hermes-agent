"""Wave-budget monitor (sysplan gap #4): occupancy tiering, stand-down gates, commit
semantics, telemetry, and the finalizer's env-scoped seam.

The compressor and agent are duck-typed — the monitor reads the same attributes the
stack itself reads (``_resolved_context_length``, ``_threshold_tokens``,
``last_prompt_tokens``, the micro knobs), so a SimpleNamespace stand-in exercises the
real tiering without a live session. The workspace is a tmp dir, so telemetry and
offload artifacts stay inside the test."""

import json
import logging
from types import SimpleNamespace

import pytest

from agent.wave_budget import (
    WaveBudgetSettings,
    evaluate,
    wave_budget_after_turn,
    wave_budget_tick,
)

pytestmark = [
    pytest.mark.unit,
    pytest.mark.xdist_group("wave_budget"),
    pytest.mark.allow_real_home_io,
]

SETTINGS = WaveBudgetSettings(enabled=True, offload_threshold=0.55, micro_threshold=0.65)
WINDOW = 100_000


def _compressor(**over):
    base = dict(
        _resolved_context_length=WINDOW,
        _threshold_tokens=int(WINDOW * 0.75),
        last_prompt_tokens=0,
        proactive_prune_tokens=None,
        _micro_compact_enabled=False,
        _micro_compact_every_n_turns=1,
        _micro_compact_turns_since_pass=0,
    )
    base.update(over)
    return SimpleNamespace(**base)


def _agent(compressor, **over):
    base = dict(
        context_compressor=compressor,
        session_id="s-test",
        _inflight_turn_session_id="s-test",
        compression_enabled=True,
        compression_checkpoint_required=False,
        _persist_disabled=False,
    )
    base.update(over)
    return SimpleNamespace(**base)


def _logger():
    return logging.getLogger("test.wave_budget")


def _msgs(n=6):
    out = []
    for i in range(n):
        if i % 2 == 0:
            out.append({"role": "user", "content": f"u{i}"})
        else:
            out.append({"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 200})
    return out


def _telemetry_rows(workspace):
    path = workspace / "wave_budget" / "telemetry.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


# --------------------------------------------------------------------------- evaluate

class TestEvaluate:
    def test_disabled(self):
        comp = _compressor(last_prompt_tokens=60_000)
        assert evaluate(_agent(comp), settings=WaveBudgetSettings(enabled=False)) is None

    def test_no_compressor(self):
        assert evaluate(_agent(None), settings=SETTINGS) is None

    def test_unresolved_window(self):
        comp = _compressor(_resolved_context_length=0, last_prompt_tokens=50_000)
        assert evaluate(_agent(comp), settings=SETTINGS) is None

    def test_zero_tokens_stands_down(self):
        comp = _compressor(last_prompt_tokens=0)
        assert evaluate(_agent(comp), settings=SETTINGS) is None

    @pytest.mark.parametrize(
        ("tokens", "action", "micro_capable"),
        [
            (40_000, "ok", False),
            (56_000, "offload", False),
            # The 0.65-0.75 band: the micro tier when the compressor still exposes
            # ``_micro_compact``; degraded to offload when it does not (upstream
            # retired micro-compaction in 4d3abd9fac6 — the new architecture).
            (66_000, "micro_compact", True),
            (66_000, "offload", False),
            (76_000, "defer", False),
        ],
    )
    def test_tiers(self, tokens, action, micro_capable):
        over = {}
        if micro_capable:
            over = {"_micro_compact_enabled": True, "_micro_compact": lambda messages, **kw: []}
        comp = _compressor(last_prompt_tokens=tokens, **over)
        verdict = evaluate(_agent(comp), settings=SETTINGS)
        assert verdict is not None
        assert verdict.action == action
        assert verdict.consumed == tokens
        assert verdict.window == WINDOW
        assert verdict.threshold == int(WINDOW * 0.75)
        assert verdict.committed is False

    def test_threshold_falls_back_to_three_quarters(self):
        comp = _compressor(_threshold_tokens=0, last_prompt_tokens=40_000)
        verdict = evaluate(_agent(comp), settings=SETTINGS)
        assert verdict.threshold == int(WINDOW * 0.75)

    def test_from_config_clamps_misordered_thresholds(self):
        # A mis-ordered pair would invert the tiers; from_config swaps them.
        settings = WaveBudgetSettings.from_config(
            {"compression": {"wave_budget": {"offload_threshold": 0.8, "micro_threshold": 0.7}}}
        )
        assert settings.offload_threshold == 0.7
        assert settings.micro_threshold == 0.8


# ------------------------------------------------------------------------- wave tick

class TestWaveBudgetTick:
    def test_stand_down_on_checkpoint(self, tmp_path):
        comp = _compressor(last_prompt_tokens=60_000)
        agent = _agent(comp, compression_checkpoint_required=True)
        assert wave_budget_tick(agent, [1], task_id="t1", workspace=tmp_path,
                                settings=SETTINGS) is None

    def test_stand_down_on_persist_disabled(self, tmp_path):
        comp = _compressor(last_prompt_tokens=60_000)
        agent = _agent(comp, _persist_disabled=True)
        assert wave_budget_tick(agent, [1], task_id="t1", workspace=tmp_path,
                                settings=SETTINGS) is None

    def test_stand_down_when_compression_disabled(self, tmp_path):
        comp = _compressor(last_prompt_tokens=60_000)
        agent = _agent(comp, compression_enabled=False)
        assert wave_budget_tick(agent, [1], task_id="t1", workspace=tmp_path,
                                settings=SETTINGS) is None

    def test_empty_messages_stands_down(self, tmp_path):
        comp = _compressor(last_prompt_tokens=60_000)
        assert wave_budget_tick(_agent(comp), [], task_id="t1", workspace=tmp_path,
                                settings=SETTINGS) is None

    def test_ok_tier_writes_telemetry_without_commit(self, tmp_path):
        comp = _compressor(last_prompt_tokens=40_000)
        messages = _msgs()
        verdict = wave_budget_tick(_agent(comp), messages, task_id="t1", workspace=tmp_path,
                                   settings=SETTINGS)
        assert verdict.action == "ok"
        assert verdict.committed is False
        assert len(messages) == 6
        rows = _telemetry_rows(tmp_path)
        assert len(rows) == 1
        assert rows[0]["event"] == "wave_budget"
        assert rows[0]["action"] == "ok"
        assert rows[0]["committed"] is False
        assert rows[0]["consumed"] == 40_000
        assert rows[0]["window"] == WINDOW
        assert rows[0]["threshold"] == int(WINDOW * 0.75)
        assert rows[0]["task_id"] == "t1"
        assert rows[0]["session_id"] == "s-test"
        assert rows[0]["turn"] == 1
        assert rows[0]["history_len"] == 6

    def test_offload_commits_splice_and_digest(self, tmp_path):
        pruned = _msgs(2)
        calls = {}

        def fake_prune(msgs, current_tokens=None, **kw):
            calls["current_tokens"] = current_tokens
            return pruned, 3

        comp = _compressor(last_prompt_tokens=60_000, prune_tool_results_only=fake_prune)
        messages = _msgs(6)
        verdict = wave_budget_tick(_agent(comp), messages, task_id="t1", workspace=tmp_path,
                                   settings=SETTINGS)
        # In-place splice: the caller's list object is now the pruned one.
        assert len(messages) == 2
        assert verdict.action == "offload"
        assert verdict.committed is True
        assert verdict.changed == 3
        assert calls["current_tokens"] == 60_000
        # The verifiability receipt is on disk, not just the count.
        digests = list((tmp_path / "wave_budget").glob("offload_*.md"))
        assert len(digests) == 1
        body = digests[0].read_text()
        assert "3 tool result(s) shortened to stubs" in body
        assert "byte-exact archives" in body
        rows = _telemetry_rows(tmp_path)
        assert rows[0]["committed"] is True
        assert rows[0]["changed"] == 3

    def test_offload_noop_does_not_commit(self, tmp_path):
        messages = _msgs(6)
        comp = _compressor(
            last_prompt_tokens=60_000,
            prune_tool_results_only=lambda msgs, **kw: (msgs, 0),
        )
        verdict = wave_budget_tick(_agent(comp), messages, task_id="t1", workspace=tmp_path,
                                   settings=SETTINGS)
        assert verdict.committed is False
        assert len(messages) == 6
        assert not list((tmp_path / "wave_budget").glob("offload_*.md"))
        assert _telemetry_rows(tmp_path)[0]["committed"] is False

    def test_offload_warm_cache_sets_and_restores_trigger(self, tmp_path):
        seen = {}

        def fake_prune(msgs, current_tokens=None, **kw):
            seen["current_tokens"] = current_tokens
            # The trigger must be live while the prune runs (that is its only input).
            seen["during"] = comp.proactive_prune_tokens
            return msgs, 0

        comp = _compressor(last_prompt_tokens=60_000, prune_tool_results_only=fake_prune)
        wave_budget_tick(_agent(comp), _msgs(6), task_id="t1", workspace=tmp_path,
                         settings=SETTINGS)
        assert seen["during"] == 60_000
        assert comp.proactive_prune_tokens is None  # restored

    def test_micro_forced_pass_commits(self, tmp_path):
        shortened = _msgs(4)

        def fake_micro(messages, **kw):
            assert kw.get("turn_session_id") == "s-test"
            return shortened

        comp = _compressor(
            last_prompt_tokens=70_000,
            _micro_compact_enabled=True,
            _micro_compact_every_n_turns=1,
            _micro_compact=fake_micro,
        )
        messages = _msgs(6)
        verdict = wave_budget_tick(_agent(comp), messages, task_id="t1", workspace=tmp_path,
                                   settings=SETTINGS)
        assert verdict.action == "micro_compact"
        assert verdict.committed is True
        assert verdict.changed == 2
        assert len(messages) == 4
        # every_n=1: no pre-step; the finalizer's own gate owns the counter.
        assert comp._micro_compact_turns_since_pass == 0
        assert _telemetry_rows(tmp_path)[0]["committed"] is True

    def test_micro_cadence_prestep_for_every_n_gt_1(self, tmp_path):
        shortened = _msgs(4)
        comp = _compressor(
            last_prompt_tokens=70_000,
            _micro_compact_enabled=True,
            _micro_compact_every_n_turns=3,
            _micro_compact_turns_since_pass=0,
            _micro_compact=lambda messages, **kw: shortened,
        )
        verdict = wave_budget_tick(_agent(comp), _msgs(6), task_id="t1", workspace=tmp_path,
                                   settings=SETTINGS)
        assert verdict.committed is True
        # Stepped to every_n - 1 so the finalizer's next increment lands on the boundary.
        assert comp._micro_compact_turns_since_pass == 2

    def test_micro_disabled_degrades_without_commit(self, tmp_path):
        comp = _compressor(last_prompt_tokens=70_000, _micro_compact_enabled=False)
        messages = _msgs(6)
        verdict = wave_budget_tick(_agent(comp), messages, task_id="t1", workspace=tmp_path,
                                   settings=SETTINGS)
        # New architecture: micro-compaction is retired upstream (4d3abd9fac6), so the
        # 0.65-0.75 band degrades to offload at evaluate time; with no prune machinery
        # on the compressor the tier stands down without committing.
        assert verdict.action == "offload"
        assert "degraded to offload" in verdict.reason
        assert verdict.committed is False
        assert len(messages) == 6

    def test_telemetry_never_raises_into_the_tick(self, tmp_path, monkeypatch):
        # A broken workspace (a file where the directory should be) must not block the tick.
        (tmp_path / "wave_budget").write_text("not a directory")
        comp = _compressor(last_prompt_tokens=40_000)
        verdict = wave_budget_tick(_agent(comp), _msgs(6), task_id="t1", workspace=tmp_path,
                                   settings=SETTINGS)
        assert verdict is not None
        assert verdict.action == "ok"


# ------------------------------------------------------- finalizer seam (env-scoped)

class TestAfterTurnSeam:
    def test_stands_down_without_kanban_workspace(self, tmp_path, monkeypatch):
        monkeypatch.delenv("HERMES_KANBAN_WORKSPACE", raising=False)
        called = []
        monkeypatch.setattr(
            "agent.wave_budget.wave_budget_tick",
            lambda *a, **kw: called.append(kw.get("workspace")) or "V",
        )
        assert wave_budget_after_turn(_agent(_compressor()), _msgs(2), "t1", _logger()) is None
        assert called == []

    def test_ticks_with_workspace_env(self, tmp_path, monkeypatch):
        monkeypatch.setenv("HERMES_KANBAN_WORKSPACE", str(tmp_path))
        called = []
        monkeypatch.setattr(
            "agent.wave_budget.wave_budget_tick",
            lambda *a, **kw: called.append(kw.get("workspace")) or "V",
        )
        result = wave_budget_after_turn(_agent(_compressor()), _msgs(2), "t1", _logger())
        assert result == "V"
        assert called == [str(tmp_path)]

    def test_blank_env_stands_down(self, tmp_path, monkeypatch):
        monkeypatch.setenv("HERMES_KANBAN_WORKSPACE", "   ")
        called = []
        monkeypatch.setattr(
            "agent.wave_budget.wave_budget_tick",
            lambda *a, **kw: called.append(1) or "V",
        )
        assert wave_budget_after_turn(_agent(_compressor()), _msgs(2), "t1", _logger()) is None
        assert called == []

    def test_tick_exception_is_swallowed(self, tmp_path, monkeypatch):
        monkeypatch.setenv("HERMES_KANBAN_WORKSPACE", str(tmp_path))

        def boom(*a, **kw):
            raise RuntimeError("compressor exploded")

        monkeypatch.setattr("agent.wave_budget.wave_budget_tick", boom)
        assert wave_budget_after_turn(_agent(_compressor()), _msgs(2), "t1", _logger()) is None