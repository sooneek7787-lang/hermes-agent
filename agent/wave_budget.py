"""Wave budget: the context-occupancy monitor at kanban worker wave ticks.

sysplan gap #4 — context degrades before the task ends (lost-in-the-middle): ~51k
tokens of static auto_load, memory injections and heavy tool outputs dilute
attention, and the worker re-verifies its own contract mid-wave. The existing
stack only reacts at ``0.75 × window`` (full LLM compaction) or on a cadence
(``micro_compact``); between those the window silently fills.

The monitor runs at each kanban worker wave tick — the turn finalizer's persist seam
(``agent/turn_finalizer._persist_step``, right after the micro-compaction pass and
BEFORE ``_persist_session``, so a committed splice is durable) — and escalates in
tiers, cheapest first:

===============  ==========================  ==========================================
tier             condition                   action
===============  ==========================  ==========================================
``ok``           pct < offload               nothing
``offload``      offload ≤ pct < micro       the deterministic no-LLM tool-result prune
                                             (existing machinery: byte-exact archives +
                                             stubs), triggered at exactly the current
                                             occupancy, plus a workspace digest file so
                                             the offload is verifiable per task
``micro_compact`` micro ≤ pct < compress     one forced micro-compaction pass (cadence
                                             bypassed), when ``compression.micro_compact``
                                             is on; otherwise it degrades to ``offload``
``defer``        pct ≥ compress (0.75)       the existing ``should_compress`` full path
===============  ==========================  ==========================================

Per-tick telemetry: one JSON line per tick in ``<workspace>/wave_budget/telemetry.jsonl``
(occupancy, pct, action, history length) — the measurement source for "average prompt
tokens per wave turn" (sysplan acceptance #1).

Consumption reads are CACHED-only (``_resolved_context_length`` / ``_threshold_tokens``
/ ``last_prompt_tokens``): the lazy properties can fire a synchronous /models probe and
telemetry must never be the thing that blocks a tick (same contract as the micro-
compaction telemetry).

Config: ``compression.wave_budget`` — ``{enabled, offload_threshold, micro_threshold}``.
The hook lives only on the kanban worker path, so ``enabled`` defaulting to True is
scoped to waves by construction: a gateway DM or CLI turn never reaches
``wave_budget_after_turn`` because its process carries no ``HERMES_KANBAN_WORKSPACE``.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("agent.wave_budget")

#: Tier boundaries as fractions of the model context window. The compress tier is the
#: existing 0.75 (``threshold_percent`` in the context-engine contract); the two lower
#: tiers are wave-budget specific and config-tunable.
DEFAULT_OFFLOAD_THRESHOLD = 0.55
DEFAULT_MICRO_THRESHOLD = 0.65


@dataclass
class WaveBudgetSettings:
    """``compression.wave_budget`` from config; defaults when the block is absent."""

    enabled: bool = True
    offload_threshold: float = DEFAULT_OFFLOAD_THRESHOLD
    micro_threshold: float = DEFAULT_MICRO_THRESHOLD

    @classmethod
    def from_config(cls, user_config: dict | None = None) -> WaveBudgetSettings:
        if user_config is None:
            try:
                from hermes_cli.config import load_config_readonly
                user_config = load_config_readonly()
            except Exception:
                user_config = {}
        block = None
        if isinstance(user_config, dict):
            compression = user_config.get("compression")
            if isinstance(compression, dict):
                block = compression.get("wave_budget")
        if not isinstance(block, dict):
            return cls()

        def _float(key: str, default: float) -> float:
            value = block.get(key)
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError):
                return default

        offload = _float("offload_threshold", DEFAULT_OFFLOAD_THRESHOLD)
        micro = _float("micro_threshold", DEFAULT_MICRO_THRESHOLD)
        # A mis-ordered pair would invert the tiers; clamp micro above offload.
        if micro < offload:
            offload, micro = micro, offload
        return cls(enabled=bool(block.get("enabled", True)), offload_threshold=offload, micro_threshold=micro)


@dataclass
class WaveBudgetVerdict:
    """The monitor's decision for one tick. ``action`` is the tier taken (or ``ok``);
    ``committed`` says whether the tier's action actually changed the history."""

    action: str  # "ok" | "offload" | "micro_compact" | "defer"
    consumed: int
    window: int
    threshold: int  # the full-compression threshold (0.75 × window)
    pct: float
    reason: str
    committed: bool = False
    changed: int = 0  # messages removed / results shortened, when the action committed

    def as_telemetry(self, **extra: Any) -> dict:
        payload = {
            "event": "wave_budget", "ts": int(time.time()), "action": self.action,
            "committed": self.committed, "consumed": self.consumed, "window": self.window,
            "threshold": self.threshold, "pct": round(self.pct, 4), "reason": self.reason,
            "changed": self.changed,
        }
        payload.update(extra)
        return payload


def evaluate(agent: Any, settings: WaveBudgetSettings | None = None) -> Optional[WaveBudgetVerdict]:
    """Pure tier decision from the compressor's cached occupancy. ``None`` when the
    window is unresolved or nothing has been consumed yet (a fresh worker's first tick
    before any API response) — the monitor never probes a lazy property to decide."""
    settings = settings or WaveBudgetSettings.from_config()
    if not settings.enabled:
        return None
    compressor = getattr(agent, "context_compressor", None)
    if compressor is None:
        return None
    window = getattr(compressor, "_resolved_context_length", None)
    if not isinstance(window, int) or window <= 0:
        return None  # unresolved window: cached reads only, never a /models probe
    threshold = getattr(compressor, "_threshold_tokens", None)
    if not isinstance(threshold, int) or threshold <= 0:
        threshold = int(window * 0.75)
    consumed = getattr(compressor, "last_prompt_tokens", 0)
    if not isinstance(consumed, int) or consumed <= 0:
        return None
    pct = consumed / window
    if consumed >= threshold:
        action, reason = "defer", "full compaction threshold reached; should_compress owns this tick"
    elif pct >= settings.micro_threshold:
        # Upstream retired micro-compaction (4d3abd9fac6): the compressor no longer carries
        # ``_micro_compact``. When it is gone the micro tier degrades to the deterministic
        # offload pass; only a compressor that still exposes it keeps the forced-micro path.
        if callable(getattr(compressor, "_micro_compact", None))                 and getattr(compressor, "_micro_compact_enabled", False) is True:
            action, reason = "micro_compact", f"pct={pct:.3f} >= micro_threshold={settings.micro_threshold}"
        else:
            action, reason = "offload", f"pct={pct:.3f} >= micro_threshold={settings.micro_threshold} (micro retired; degraded to offload)"
    elif pct >= settings.offload_threshold:
        action, reason = "offload", f"pct={pct:.3f} >= offload_threshold={settings.offload_threshold}"
    else:
        action, reason = "ok", f"pct={pct:.3f} < offload_threshold={settings.offload_threshold}"
    return WaveBudgetVerdict(action=action, consumed=consumed, window=window,
                             threshold=threshold, pct=pct, reason=reason)


def wave_budget_tick(
    agent: Any, messages: list[dict[str, Any]], *,
    task_id: str | None = None, workspace: str | Path | None = None,
    settings: WaveBudgetSettings | None = None,
) -> Optional[WaveBudgetVerdict]:
    """One wave tick: evaluate, act, emit telemetry. Returns the verdict (``None`` when
    the monitor stood down). Never raises into the turn: every failure is a debug log —
    the monitor is an optimization, not a correctness path.

    *messages* is the kanban worker's live history; a committed offload/micro pass
    splices it IN PLACE (``messages[:] = result``) so the next card turn sees it.
    """
    try:
        settings = settings or WaveBudgetSettings.from_config()
        if not settings.enabled:
            return None
        if not isinstance(messages, list) or not messages:
            return None
        # Same stand-down gates as the finalizer's micro path: a checkpointed compaction
        # owns the transcript, and a persistence-isolated agent must not rewrite rows.
        if getattr(agent, "compression_checkpoint_required", False) is True:
            return None
        if getattr(agent, "_persist_disabled", False):
            return None
        if not getattr(agent, "compression_enabled", True):
            return None
        verdict = evaluate(agent, settings)
        if verdict is None:
            return None
        turn = getattr(agent, "_wave_budget_turn", 0) + 1
        agent._wave_budget_turn = turn
        if verdict.action == "offload":
            verdict = _run_offload(agent, messages, verdict, task_id=task_id, workspace=workspace)
        elif verdict.action == "micro_compact":
            changed = _run_micro(agent, messages, task_id=task_id)
            if changed:
                verdict = replace(verdict, committed=True, changed=changed)
        _write_telemetry(agent, verdict, turn=turn, task_id=task_id, workspace=workspace, messages=messages)
        return verdict
    except Exception as exc:  # health: the monitor never blocks a wave tick
        logger.debug("wave budget tick failed: %s", exc, exc_info=True)
        return None


def wave_budget_after_turn(
    agent: Any, messages: list[dict[str, Any]], task_id: str | None, logger: Any,
) -> Optional[WaveBudgetVerdict]:
    """The finalizer's seam: one wave tick per settled kanban worker turn, called from
    ``_persist_step`` right after the micro-compaction pass and BEFORE
    ``_persist_session``, so a committed splice is durable (the offload tier persists its
    rewritten rows in place; the micro tier's removed rows must not come back from the
    store on the next turn).

    Kanban scoping is by process env, not by call site: only a kanban worker's process
    carries ``HERMES_KANBAN_WORKSPACE`` (the dispatcher sets it at spawn), so a gateway DM
    or CLI turn reaching the same finalizer stands the monitor down without any
    per-surface flag. The workspace doubles as the telemetry/offload-artifact directory.
    Never raises into the finalizer."""
    try:
        workspace = (os.environ.get("HERMES_KANBAN_WORKSPACE") or "").strip()
        if not workspace:
            return None  # not a kanban worker process: DM, CLI, or a delegated child
        return wave_budget_tick(agent, messages, task_id=task_id, workspace=workspace)
    except Exception as exc:  # health: the hook is an optimization, never a correctness path
        try:
            logger.debug("wave budget after-turn hook failed: %s", exc, exc_info=True)
        except Exception:
            pass
        return None


def _run_offload(
    agent: Any, messages: list[dict[str, Any]], verdict: WaveBudgetVerdict, *,
    task_id: str | None, workspace: str | Path | None,
) -> WaveBudgetVerdict:
    """The offload tier: the deterministic no-LLM tool-result prune, triggered at exactly
    the current occupancy. ``prune_tool_results_only`` gates on ``proactive_prune_tokens``
    (opt-in, 0=off) unless the provider cache is already cold; the monitor sets the
    trigger to *consumed* for the duration of the call so the tier fires on occupancy
    alone, then restores the operator's value. The prune's own reclaim/rearm gates still
    apply — the trigger only answers "is the window full enough", nothing else.
    """
    compressor = getattr(agent, "context_compressor", None)
    prune = getattr(compressor, "prune_tool_results_only", None)
    if not callable(prune):
        return verdict
    from agent.prompt_cache_clock import prompt_cache_is_cold
    cold = bool(prompt_cache_is_cold(agent))
    prev = getattr(compressor, "proactive_prune_tokens", 0)
    restored = False
    if not cold and (not prev or prev > verdict.consumed):
        compressor.proactive_prune_tokens = verdict.consumed
        restored = True
    try:
        pruned_msgs, pruned_n = prune(messages, current_tokens=verdict.consumed, cold_cache=cold)
    except Exception:
        logger.debug("wave budget offload: prune failed", exc_info=True)
        return verdict
    finally:
        if restored:
            compressor.proactive_prune_tokens = prev
    # Standard no-op contract: only a NEW list with a non-zero count is a commit.
    if not pruned_n or pruned_msgs is messages:
        return verdict
    messages[:] = pruned_msgs
    from agent.compaction.conversation_compression import _reset_read_dedup_caches
    _reset_read_dedup_caches(task_id, session_id=getattr(agent, "session_id", "") or "")
    if getattr(compressor, "_flush_scan_cursor_invalidated", False):
        compressor._flush_scan_cursor_invalidated = False
        agent._db_flush_scan_prefix = None
    _write_offload_digest(agent, verdict, pruned_n, len(pruned_msgs), task_id=task_id, workspace=workspace)
    return replace(verdict, committed=True, changed=pruned_n)


def _run_micro(agent: Any, messages: list[dict[str, Any]], *, task_id: str | None) -> int:
    """The micro tier: one forced micro-compaction pass. Same gates as the finalizer's
    ``_micro_compact_after_turn`` (strict ``is True`` + callable — plugin engines and
    MagicMock compressors pass duck checks and would wipe the transcript); the cadence
    counter is stepped so the pass runs NOW instead of waiting for the Nth turn.
    Returns the number of messages removed (0 = no-op)."""
    compressor = getattr(agent, "context_compressor", None)
    if (getattr(compressor, "_micro_compact_enabled", False) is not True
            or not callable(getattr(compressor, "_micro_compact", None))):
        return 0
    if getattr(agent, "compression_checkpoint_required", False) is True:
        return 0
    if getattr(agent, "_persist_disabled", False):
        return 0
    every_n = max(1, int(getattr(compressor, "_micro_compact_every_n_turns", 1) or 1))
    if every_n > 1:
        # The gate increments then compares; stepping to every_n - 1 makes the next
        # increment land exactly on the boundary (and reset the counter itself).
        compressor._micro_compact_turns_since_pass = every_n - 1
    if callable(adopt := getattr(compressor, "adopt_main_credential", None)):
        adopt(agent)  # this turn may have rotated the key; never summarize on the old copy
    before = len(messages)
    result = compressor._micro_compact(messages, turn_session_id=getattr(agent, "_inflight_turn_session_id", None))
    if not (isinstance(result, list) and result) or result is messages:
        return 0
    messages[:] = result
    if getattr(compressor, "_flush_scan_cursor_invalidated", False):
        compressor._flush_scan_cursor_invalidated = False
        agent._db_flush_scan_prefix = None
    removed = before - len(result)
    if removed:
        # The pass summarized tool results away: a repeat read must serve them again.
        from agent.compaction.conversation_compression import _reset_read_dedup_caches
        _reset_read_dedup_caches(task_id, session_id=getattr(agent, "session_id", "") or "")
    return max(0, removed)


def _telemetry_dir(task_id: str | None, workspace: str | Path | None) -> Optional[Path]:
    """``<workspace>/wave_budget`` when a workspace is known (the kanban task's own
    workspace — the offload artifacts are then verifiable next to the task), else
    ``$TMPDIR/wave_budget``. ``None`` when neither resolves."""
    base: Optional[Path] = None
    if workspace:
        base = Path(workspace)
    else:
        ws = (os.environ.get("HERMES_KANBAN_WORKSPACE") or "").strip()
        base = Path(ws) if ws else None
    if base is None or not str(base).strip():
        tmp = (os.environ.get("TMPDIR") or "").strip()
        base = Path(tmp) / "wave_budget" if tmp else None
    if base is None:
        return None
    target = base if base.name == "wave_budget" else base / "wave_budget"
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    return target


def _write_telemetry(
    agent: Any, verdict: WaveBudgetVerdict, *, turn: int,
    task_id: str | None, workspace: str | Path | None, messages: list,
) -> None:
    """Append one JSON line per tick. Also an INFO log line so agent.log carries the
    occupancy trace even when the workspace is read-only for the worker."""
    payload = verdict.as_telemetry(
        task_id=task_id or "", session_id=getattr(agent, "session_id", "") or "",
        turn=turn, history_len=len(messages),
    )
    logger.info("wave_budget tick: %s", json.dumps(payload, sort_keys=True, separators=(",", ":")))
    directory = _telemetry_dir(task_id, workspace)
    if directory is None:
        return
    try:
        with (directory / "telemetry.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
    except OSError as exc:
        logger.debug("wave budget telemetry write failed: %s", exc)


def _write_offload_digest(
    agent: Any, verdict: WaveBudgetVerdict, pruned_n: int, history_after: int, *,
    task_id: str | None, workspace: str | Path | None,
) -> None:
    """The verifiability receipt for the offload tier (acceptance #3): what fired, at
    what occupancy, how many tool results were shortened and where their originals
    live. The prune itself already writes byte-exact archives under the spillover dir
    and every stub names its file; the digest is the task-level index a human or a
    later worker reads to confirm nothing was lost."""
    directory = _telemetry_dir(task_id, workspace)
    if directory is None:
        return
    label = task_id or getattr(agent, "session_id", "") or "session"
    name = f"offload_{label}_{int(time.time())}.md"
    content = (
        f"# Wave-budget offload — {label}\n\n"
        f"- tick occupancy: {verdict.consumed:,} / {verdict.window:,} tokens "
        f"({verdict.pct:.1%}), full-compression threshold {verdict.threshold:,}\n"
        f"- action: deterministic tool-result prune (no LLM) — {pruned_n:,} tool result(s) "
        f"shortened to stubs\n"
        f"- history: now {history_after:,} messages (older rows spliced in place)\n"
        f"- originals: byte-exact archives under the spillover dir (``cache/pruned/``); "
        f"each stub names its archive file\n"
        f"- verification: re-read any archived original; nothing is deleted, only re-pointed\n"
    )
    try:
        (directory / name).write_text(content, encoding="utf-8")
    except OSError as exc:
        logger.debug("wave budget offload digest write failed: %s", exc)