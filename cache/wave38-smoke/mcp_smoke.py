#!/usr/bin/env python3
"""Wave-38 codebase-memory-mcp MCP stdio smoke: initialize → tools/list → tools/call."""
import json, subprocess, sys, time, os

BIN = os.path.expanduser("~/hermes-agent/.worktrees/subagent-sa-1-92302eda/cache/codebase-memory-mcp-main/build/c/codebase-memory-mcp")
TARGET = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/.hermes/agent-hooks")

p = subprocess.Popen([BIN], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True, bufsize=1)

def send(obj):
    p.stdin.write(json.dumps(obj) + "\n")
    p.stdin.flush()

def recv(id_):
    """Read lines until we get a response with matching id (skip notifications)."""
    t0 = time.time()
    while time.time() - t0 < 120:
        line = p.stdout.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("id") == id_:
            return msg
    return None

# 1. initialize
t0 = time.time()
send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2024-11-05",
    "capabilities": {},
    "clientInfo": {"name": "wave38-smoke", "version": "0.1"}}})
r = recv(1)
print(f"initialize: {time.time()-t0:.2f}s")
if r is None:
    print("FAIL: no initialize response"); break_out = True
    sys.exit(1)
res = r.get("result", {})
print("  server:", res.get("serverInfo"), "proto:", res.get("protocolVersion"))
send({"jsonrpc": "2.0", "method": "notifications/initialized"})

# 2. tools/list
t0 = time.time()
send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
r = recv(2)
tools = r.get("result", {}).get("tools", []) if r else []
print(f"tools/list: {time.time()-t0:.2f}s, {len(tools)} tools")
for t in tools:
    print("  -", t.get("name"))

# 3. tools/call: list_projects (cheap, no indexing)
def call(id_, name, args):
    t0 = time.time()
    send({"jsonrpc": "2.0", "id": id_, "method": "tools/call",
          "params": {"name": name, "arguments": args}})
    r = recv(id_)
    dt = time.time() - t0
    if r is None:
        return f"TIMEOUT {dt:.1f}s", dt
    content = r.get("result", {}).get("content", [])
    txt = content[0].get("text", "") if content else json.dumps(r.get("result", {}))[:400]
    iserr = r.get("result", {}).get("isError", False) or "error" in r
    return txt[:600], dt

if any(t.get("name") == "list_projects" for t in tools):
    txt, dt = call(3, "list_projects", {})
    print(f"list_projects: {dt:.2f}s err={iserr if False else ''}\n{txt[:300]}")

# 4. index the small target
idx_name = next((t["name"] for t in tools if "index" in t.get("name", "").lower() and "repositor" in t.get("name", "").lower()), None)
if idx_name:
    txt, dt = call(4, idx_name, {"repo_path": TARGET, "mode": "fast"})
    print(f"{idx_name} ({TARGET}): {dt:.2f}s\n{txt[:500]}")

p.stdin.close()
try:
    p.wait(timeout=10)
except subprocess.TimeoutExpired:
    p.kill()
err = p.stderr.read()
if err:
    print("--- stderr (tail) ---")
    print(err[-800:])
print("SMOKE DONE")
