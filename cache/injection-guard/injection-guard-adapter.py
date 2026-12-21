#!/usr/bin/env python3
"""injection-guard adapter for Hermes shell hooks.

Hermes stdin (post_tool_call):
  {"hook_event_name": "post_tool_call", "tool_name": ..., "tool_input": ...,
   "session_id": ..., "cwd": ..., "profile": ...,
   "extra": {"result": <tool result, str|obj>, "duration_ms": ...}}
Hermes stdout directive: {"context": "..."} -> injected into the agent context.

Also accepts the Claude Code / Codex shape (hook_event_name PostToolUse /
PreToolUse with tool_response / tool_input), so `hermes hooks test` payloads
and manual piping work unchanged.

post_tool_call: scans the tool result, prints a warn context (advisory, never
blocks). pre_tool_call (optional registration): blocks pipe-to-shell forms,
exit 2 = Hermes block, message from stderr.

Log + once-per-session state live next to this file (INJECTION_GUARD_DIR).
Kill switch: CLAUDE_INJECTION_GUARD=off. Fail-open on every error.
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load_guard():
    os.environ.setdefault("INJECTION_GUARD_DIR", str(HERE))
    spec = importlib.util.spec_from_file_location(
        "injection_guard", HERE / "injection_guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        s = value.strip()
        if s[:1] in "{[":
            try:
                return json.dumps(json.loads(s), ensure_ascii=False)
            except ValueError:
                return s
        return s
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def _post(ig, data):
    extra = data.get("extra") if isinstance(data.get("extra"), dict) else {}
    raw = extra.get("result", data.get("tool_response"))
    # Hermes result is a dict/list; flatten it like Claude's tool_response.
    # (json.dumps would add \n escapes, and a match near regex syntax is then
    # misjudged as a citation and downgraded to low — measured in smoke.)
    body = ig.flatten(raw) if isinstance(raw, (dict, list, tuple)) else _as_text(raw)
    if not body.strip():
        return 0
    claude = {
        "hook_event_name": "PostToolUse",
        "tool_name": data.get("tool_name") or "?",
        "tool_response": body,
        "session_id": str(data.get("session_id") or ""),
    }
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ig.post_tool_use(claude)
    out = buf.getvalue().strip()
    if not out:
        return 0
    try:
        ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    except (ValueError, KeyError, TypeError):
        ctx = out
    print(json.dumps({"context": ctx}, ensure_ascii=False))
    return 0


def _pre(ig, data):
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    cmd = tool_input.get("command") or ""
    m = ig.pipe_to_shell_match(cmd)
    if not m:
        return 0
    ig.log("pre-block", tool=data.get("tool_name") or "?", agent="hermes",
           session=ig._session_tag(str(data.get("session_id") or "")),
           pattern=ig.redact(cmd[m.start():m.end()][:120]),
           command=ig.redact(cmd[:200].replace("\n", " ")))
    sys.stderr.write(
        "INJECTION GUARD — command blocked.\n\n"
        f"Pattern: “{cmd[m.start():m.end()][:120]}”\n\n"
        "Downloaded content is about to become code that runs. Download to a "
        "file, READ it, then run it knowingly; or use a package manager with "
        "a pinned version.\n")
    return 2  # Hermes: exit 2 on pre_tool_call = block, message from stderr


def main():
    if os.environ.get("CLAUDE_INJECTION_GUARD", "").lower() in ("off", "0", "false"):
        return 0
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(data, dict):
        return 0
    event = data.get("hook_event_name", "")
    ig = _load_guard()
    if event in ("post_tool_call", "PostToolUse"):
        return _post(ig, data)
    if event in ("pre_tool_call", "PreToolUse"):
        return _pre(ig, data)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # a guard never breaks the session
        sys.stderr.write(f"injection-guard adapter error: {type(exc).__name__}: {exc}\n")
        sys.exit(0)