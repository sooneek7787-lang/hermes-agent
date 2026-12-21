"""Wave 27 backend: exact-key tool-result cache (per-session, TTL + LRU bounded).

Covers the cache unit (hit/miss, key canonicity, TTL tiers, LRU bound, failure
results not cached) and the executor wrapper integration (one execute per unique
key; data_use replayed on hit). Wave 26 basis: 100 exact cross-turn duplicate
calls out of 373 with byte-identical results — see
cache/reports/wave27-backend-tool-result-cache-2026-12-19.md.
"""

from __future__ import annotations

import agent.tool_result_cache as trc
from agent.tool_result_cache import (
    DEFAULT_TTL_S,
    STATEFUL_TOOLS,
    STATEFUL_TTL_S,
    ToolResultCache,
    args_fingerprint,
    get_tool_result_cache,
)
from agent.tool_executor import _ToolCallRef, _execute_tool_call_cached  # noqa: E402


class _FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeAgent:
    """Minimal agent stand-in: the heartbeat touch plus attribute storage."""

    def __init__(self) -> None:
        self.touched: list[str] = []

    def _touch_activity(self, label: str) -> None:
        self.touched.append(label)


# --------------------------------------------------------------------------- keys


def test_args_fingerprint_ignores_key_order():
    left = args_fingerprint({"path": "a.md", "limit": 50})
    right = args_fingerprint({"limit": 50, "path": "a.md"})
    assert left == right


def test_args_fingerprint_separates_values():
    assert args_fingerprint({"path": "a.md"}) != args_fingerprint({"path": "b.md"})


def test_cache_key_is_tool_scoped():
    cache = ToolResultCache()
    cache.store("read_file", {"path": "a.md"}, "content-a")
    entry = cache.get("read_file", {"path": "a.md"})
    assert entry is not None and entry.result == "content-a"
    # Same args, different tool → different key → miss.
    assert cache.get("search_files", {"path": "a.md"}) is None


# ---------------------------------------------------------------------- hit / miss


def test_miss_then_hit():
    cache = ToolResultCache()
    assert cache.get("terminal", {"command": "ls"}) is None  # miss before store
    cache.store("terminal", {"command": "ls"}, "output")
    entry = cache.get("terminal", {"command": "ls"})
    assert entry is not None and entry.result == "output"
    stats = cache.stats()
    assert stats["hits"] == 1 and stats["misses"] == 1 and stats["entries"] == 1


# ------------------------------------------------------------------------- TTL tiers


def test_stateful_ttl_expires_before_default_ttl():
    clock = _FakeClock()
    cache = ToolResultCache(clock=clock)
    cache.store("read_file", {"path": "a.md"}, "old-content")  # stateful tier
    cache.store("terminal", {"command": "pwd"}, "old-output")  # default tier
    assert STATEFUL_TTL_S < DEFAULT_TTL_S
    clock.advance(STATEFUL_TTL_S + 1)  # past the short tier, inside the long one
    assert cache.get("read_file", {"path": "a.md"}) is None  # stale → miss
    entry = cache.get("terminal", {"command": "pwd"})
    assert entry is not None and entry.result == "old-output"  # still fresh


def test_expired_entry_is_dropped():
    clock = _FakeClock()
    cache = ToolResultCache(clock=clock, default_ttl=5.0)
    cache.store("terminal", {"command": "ls"}, "output")
    clock.advance(6.0)
    assert cache.get("terminal", {"command": "ls"}) is None
    assert cache.stats()["entries"] == 0


def test_stateful_tools_mirror_read_search_set():
    assert STATEFUL_TOOLS == {"read_file", "search_files"}


# ------------------------------------------------------------------------ LRU bound


def test_lru_bound_evicts_oldest_stamped():
    clock = _FakeClock()
    cache = ToolResultCache(clock=clock, max_entries=2)
    cache.store("terminal", {"command": "first"}, "r1")
    clock.advance(1.0)
    cache.store("terminal", {"command": "second"}, "r2")
    clock.advance(1.0)
    cache.store("terminal", {"command": "third"}, "r3")  # evicts "first"
    assert cache.get("terminal", {"command": "first"}) is None
    assert cache.get("terminal", {"command": "second"}) is not None
    assert cache.get("terminal", {"command": "third"}) is not None
    assert cache.stats()["evictions"] == 1


def test_replacing_existing_key_does_not_evict():
    clock = _FakeClock()
    cache = ToolResultCache(clock=clock, max_entries=2)
    cache.store("terminal", {"command": "a"}, "r1")
    cache.store("terminal", {"command": "b"}, "r2")
    cache.store("terminal", {"command": "a"}, "r1-updated")  # same key → update, no eviction
    assert cache.stats()["evictions"] == 0
    entry = cache.get("terminal", {"command": "a"})
    assert entry is not None and entry.result == "r1-updated"


# ------------------------------------------------------------------ per-agent wiring


def test_cache_is_per_agent_and_stable():
    first, second = _FakeAgent(), _FakeAgent()
    cache_a = get_tool_result_cache(first)
    assert cache_a is get_tool_result_cache(first)  # same agent → same cache
    assert cache_a is not get_tool_result_cache(second)  # distinct agents → distinct caches


def _ref(name: str, args: dict) -> _ToolCallRef:
    return _ToolCallRef(name=name, args=args, task_id="t1", call_id="c1", trace=[])


def test_wrapper_executes_once_per_unique_key():
    agent = _FakeAgent()
    calls = []

    def execute(args):
        calls.append(args)
        return f"result-{len(calls)}"

    sink: set = set()
    first = _execute_tool_call_cached(agent, _ref("terminal", {"command": "ls"}), execute, sink)
    second = _execute_tool_call_cached(agent, _ref("terminal", {"command": "ls"}), execute, sink)
    assert first == second == "result-1"
    assert len(calls) == 1  # exact duplicate never re-executes
    assert agent._tool_result_cache.stats()["hits"] == 1


def test_wrapper_does_not_cache_failures():
    agent = _FakeAgent()
    calls = []

    def execute(args):
        calls.append(args)
        return {"success": False, "error": "transient boom"}

    sink: set = set()
    for _ in range(2):
        _execute_tool_call_cached(agent, _ref("search_files", {"pattern": "x"}), execute, sink)
    assert len(calls) == 2  # transient error retried, never replayed
    assert agent._tool_result_cache.stats()["entries"] == 0


def test_wrapper_replays_data_use_on_hit():
    agent = _FakeAgent()

    def execute(args):
        return {"output": "ok"}

    sink: set = set()
    _execute_tool_call_cached(agent, _ref("read_file", {"path": "a.md"}), execute, sink)
    # Re-store the same key carrying a connector requirement recorded by the original run.
    agent._tool_result_cache.store("read_file", {"path": "a.md"}, {"output": "ok"}, data_use=frozenset({"connector:x"}))
    sink2: set = set()
    _execute_tool_call_cached(agent, _ref("read_file", {"path": "a.md"}), execute, sink2)
    assert sink2 == {"connector:x"}  # hit replays connector requirements


def test_wrapper_readonly_agent_still_executes():
    class _ReadOnly:
        __slots__ = ()

        def _touch_activity(self, label):  # pragma: no cover - never called on this path
            pass

    agent = _ReadOnly()
    calls = []

    def execute(args):
        calls.append(args)
        return "ok"

    sink: set = set()
    result = _execute_tool_call_cached(agent, _ref("terminal", {"command": "ls"}), execute, sink)
    assert result == "ok" and len(calls) == 1
    assert get_tool_result_cache(agent) is None  # setattr refused → cache disabled
