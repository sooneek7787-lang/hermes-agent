"""Per-session exact-key tool-result cache (wave 27 backend).

Wave 26 measured 100 exact cross-turn duplicate tool calls out of 373 in six
sampled sessions (rate 0.268), with byte-identical results for every repeat —
an exact ``(tool_name, args)`` cache is staleness-safe by construction. This
module adds the cache plus two backstops for what the measurement cannot see:

* **TTL tiers** — every entry expires after ``ttl`` seconds. Tools whose result
  observes mutable state (file reads/searches, mirroring
  ``tools/calls.py::_READ_SEARCH_TOOLS``) get the short ``STATEFUL_TTL_S``;
  everything else gets ``DEFAULT_TTL_S``. Choice documented in the wave 27
  report: TTL over mtime invalidation because a hit must not pay a stat
  syscall per lookup and ``search_files`` targets directories whose mtime does
  not track content edits. TTL is deterministic in tests and bounded by design.
* **LRU bound** — past ``max_entries`` the oldest-stamped entry is evicted via
  :func:`agent.cache_bounds.evict_oldest`, so a long session cannot grow the
  cache without bound (same policy shape as the prompt-cache bounds).

Failed results (``agent.display._detect_tool_failure``) are NOT cached: a
transient error must be retried, not replayed. The cache lives on the agent
instance (one AIAgent per session; delegated children get their own), keyed by
``(tool_name, args_fingerprint)`` where the fingerprint is sha256 over
canonical JSON (sorted keys) of the args — key order in the model's arguments
never splits the cache.

Thread safety: concurrent tool batches execute in worker threads sharing one
agent, so every read/write takes ``_lock``. Two identical calls inside ONE
parallel batch both miss and both execute (no in-flight dedupe); wave 26
measured same-turn duplicates = 0, so that residual is empty in practice.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass
from typing import Any

from agent.cache_bounds import evict_oldest

#: TTL for tools whose result observes mutable state (file reads/searches).
STATEFUL_TTL_S = 120.0
#: TTL for everything else — deterministic within a turn loop, cheap to replay.
DEFAULT_TTL_S = 900.0
#: Hard bound per session; oldest-stamped entry evicts first past this count.
MAX_ENTRIES = 256

#: Stateful tools get the short TTL. Mirrors ``tools/calls.py::_READ_SEARCH_TOOLS``
#: (read_file, search_files): their results depend on filesystem state that a
#: later write/patch/terminal call can mutate between repeats.
STATEFUL_TOOLS = frozenset({"read_file", "search_files"})


def args_fingerprint(args: Any) -> str:
    """sha256 over canonical JSON of ``args`` — key order never splits the cache."""
    try:
        canonical = json.dumps(args, sort_keys=True, ensure_ascii=False, default=repr)
    except (TypeError, ValueError):
        canonical = repr(args)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _entry_stored_at(entry: "_CacheEntry") -> float:
    return entry.stored_at


@dataclass(frozen=True)
class _CacheEntry:
    result: Any
    data_use: frozenset
    stored_at: float
    ttl: float

    def fresh(self, now: float) -> bool:
        return now - self.stored_at < self.ttl


class ToolResultCache:
    """Exact-key ``(tool_name, args_fingerprint)`` → result cache for one session."""

    def __init__(
        self,
        *,
        default_ttl: float = DEFAULT_TTL_S,
        stateful_ttl: float = STATEFUL_TTL_S,
        max_entries: int = MAX_ENTRIES,
        clock=time.monotonic,
    ) -> None:
        self._entries: dict[tuple[str, str], _CacheEntry] = {}
        self._lock = threading.Lock()
        self._default_ttl = float(default_ttl)
        self._stateful_ttl = float(stateful_ttl)
        self._max_entries = int(max_entries)
        self._clock = clock
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    # -- keys ------------------------------------------------------------------

    @staticmethod
    def key(tool_name: str, args: Any) -> tuple[str, str]:
        return (tool_name, args_fingerprint(args))

    def _ttl_for(self, tool_name: str) -> float:
        return self._stateful_ttl if tool_name in STATEFUL_TOOLS else self._default_ttl

    # -- operations ------------------------------------------------------------

    def get(self, tool_name: str, args: Any):
        """Return a fresh entry for the key, or ``None`` (miss; counters update)."""
        key = self.key(tool_name, args)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self.misses += 1
                return None
            now = self._clock()
            if not entry.fresh(now):
                del self._entries[key]
                self.misses += 1
                return None
            self.hits += 1
            return entry

    def store(self, tool_name: str, args: Any, result: Any, data_use: frozenset = frozenset()) -> None:
        key = self.key(tool_name, args)
        entry = _CacheEntry(
            result=result,
            data_use=data_use,
            stored_at=self._clock(),
            ttl=self._ttl_for(tool_name),
        )
        with self._lock:
            before = len(self._entries)
            evict_oldest(self._entries, key, _entry_stored_at, self._max_entries)
            if len(self._entries) < before:
                self.evictions += before - len(self._entries)
            self._entries[key] = entry

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
                "entries": len(self._entries),
            }


_CACHE_ATTR = "_tool_result_cache"


def get_tool_result_cache(agent) -> ToolResultCache | None:
    """Per-session cache attached to the agent instance; ``None`` when the agent
    cannot hold one (readonly stubs) — callers then simply always execute."""
    cache = getattr(agent, _CACHE_ATTR, None)
    if isinstance(cache, ToolResultCache):
        return cache
    fresh = ToolResultCache()
    try:
        setattr(agent, _CACHE_ATTR, fresh)
    except (AttributeError, TypeError):
        return None
    return fresh


__all__ = [
    "DEFAULT_TTL_S",
    "MAX_ENTRIES",
    "STATEFUL_TOOLS",
    "STATEFUL_TTL_S",
    "ToolResultCache",
    "args_fingerprint",
    "get_tool_result_cache",
]
