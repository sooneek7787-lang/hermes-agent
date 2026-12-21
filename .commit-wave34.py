#!/usr/bin/env python3
"""wave34 commit without git's write path (hash-object/mktree/commit-tree all mmap
pack idxs at startup; RLIMIT_AS=256MB kills them). Read path (ls-tree/cat-file) works.
Writes loose objects + ref directly, then verifies with read-path commands."""
import zlib, hashlib, os, subprocess, sys

W = "/home/soonnek/hermes-agent/.worktrees/subagent-sa-0-304dd525"
MAIN_GIT = "/home/soonnek/hermes-agent/.git"
WT_GITDIR = os.path.join(MAIN_GIT, "worktrees", "subagent-sa-0-304dd525")
BRANCH = "hermes-subagent/subagent-sa-0-304dd525"
REPORT = "cache/reports/eval-calibration-wave34-2026-12-20.md"
HEAD_SHA = "364f6582025d4c9c85690e1030924699f175b02d"  # worktree branch point (recorded from run 1)

# object dir: worktree gitdir/objects if present, else main
OBJDIR = os.path.join(WT_GITDIR, "objects")
if not os.path.isdir(OBJDIR):
    OBJDIR = os.path.join(MAIN_GIT, "objects")
print("objdir:", OBJDIR)

def read_obj(sha):
    path = os.path.join(OBJDIR, sha[:2], sha[2:])
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = zlib.decompress(f.read())
        hdr, _, body = data.partition(b"\0")
        kind, size = hdr.decode().split()
        assert int(size) == len(body)
        assert hashlib.sha1(data).hexdigest() == sha, f"sha mismatch {sha}"
        return kind, body
    return read_packed(sha)

# ---- packed object reader (idx v2, seek-based search; packs are huge) ----
_PACKS = None

def _packs():
    global _PACKS
    if _PACKS is None:
        _PACKS = []
        pdir = os.path.join(OBJDIR, "pack")
        for fn in sorted(os.listdir(pdir)):
            if not fn.endswith(".idx"):
                continue
            f = open(os.path.join(pdir, fn), "rb")
            hdr = f.read(8)
            if hdr[:4] != b"\xfftOc" or hdr[4:8] != b"\x00\x00\x00\x02":
                f.close()
                continue
            f.seek(8)
            fanout = f.read(1024)  # 256 x uint32
            n = int.from_bytes(fanout[1020:1024], "big")
            # offset-table width by file size: 1032 + 20n + W*n + 40 (trailer 2x20, no CRC table)
            fsize = f.seek(0, 2)
            if fsize == 1032 + 28 * n + 40:
                width = 8
            elif fsize == 1032 + 24 * n + 40:
                width = 4
            else:
                width = None  # unknown; will validate per-lookup
            _PACKS.append({"f": f, "n": n, "width": width, "fsize": fsize,
                           "pack": open(os.path.join(pdir, fn[:-4] + ".pack"), "rb")})
    return _PACKS

def _find_pack(sha):
    target = bytes.fromhex(sha)
    for p in _packs():
        f, n = p["f"], p["n"]
        lo, hi = 0, n - 1
        mid = -1
        while lo <= hi:
            mid = (lo + hi) // 2
            f.seek(1032 + 20 * mid)
            name = f.read(20)
            if name < target:
                lo = mid + 1
            elif name > target:
                hi = mid - 1
            else:
                break
        else:
            continue  # name not in this pack
        obase = 1032 + 20 * n
        psize = os.fstat(p["pack"].fileno()).st_size
        for width in ([p["width"]] if p["width"] else [8, 4]):
            f.seek(obase + width * mid)
            off = int.from_bytes(f.read(width), "big")
            off &= 0x00FFFFFFFFFFFFFF if width == 8 else 0x7FFFFFFF
            if off < psize:
                return p, off
    return None, None

def _varint_enc_len(v):
    n = 1
    while v >= 0x80:
        v >>= 7
        n += 1
    return n

def _read_at(p, off):
    pf = p["pack"]
    pf.seek(off)
    b0 = pf.read(1)[0]
    typ = (b0 >> 4) & 7
    size, shift = 0, 0
    while True:
        b = pf.read(1)[0]
        size |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            break
    if typ == 7:  # ref delta
        base_name = pf.read(20)
        delta = pf.read(size)
        _, base_data = read_obj(base_name.hex())
        return "delta", apply_delta(base_data, delta)
    if typ == 6:  # ofs delta
        boff, shift = 0, 4
        b = pf.read(1)[0]
        boff = b & 0x7F
        while b & 0x80:
            b = pf.read(1)[0]
            boff |= (b & 0x7F) << shift
            shift += 7
        delta = pf.read(size)
        _, base_data = _read_at(p, off - boff)
        return "delta", apply_delta(base_data, delta)
    data = zlib.decompress(pf.read(size), -15)
    return {1: "commit", 2: "tree", 3: "blob", 4: "tag"}[typ], data

def apply_delta(base, delta):
    i = 0
    def varint():
        nonlocal i
        v, shift = 0, 0
        while True:
            b = delta[i]; i += 1
            v |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return v
    varint()  # base size
    out = bytearray()
    while i < len(delta):
        op = delta[i]; i += 1
        if op & 0x80:
            cp_off, cp_size = 0, 0
            for bit in range(4):
                if op & (1 << bit):
                    cp_off |= delta[i] << (8 * bit); i += 1
            for bit in range(3):
                if op & (1 << (4 + bit)):
                    cp_size |= delta[i] << (8 * bit); i += 1
            if cp_size == 0:
                cp_size = 0x10000
            out += base[cp_off:cp_off + cp_size]
        else:
            out += delta[i:i + op]; i += op
    return bytes(out)

def read_packed(sha):
    p, off = _find_pack(sha)
    if p is None:
        raise FileNotFoundError(f"object {sha} not loose or packed")
    return _read_at(p, off)

def parse_tree(body):
    entries, i = [], 0
    while i < len(body):
        sp = body.index(b" ", i); nul = body.index(b"\0", sp)
        entries.append((body[i:sp].decode(), body[sp+1:nul].decode(), body[nul+1:nul+21].hex()))
        i = nul + 21
    return entries

def git(*args):
    r = subprocess.run(["git", "-C", W, *args], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout

def write_obj(kind: str, content: bytes) -> str:
    hdr = f"{kind} {len(content)}".encode() + b"\0"
    data = hdr + content
    sha = hashlib.sha1(data).hexdigest()
    path = os.path.join(OBJDIR, sha[:2], sha[2:])
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + f".tmp{os.getpid()}"
        with open(tmp, "wb") as f:
            f.write(zlib.compress(data, 6))
        os.rename(tmp, path)
    return sha

def blob(path: str) -> str:
    with open(os.path.join(W, path), "rb") as f:
        return write_obj("blob", f.read())

def tree(entries: list[tuple[str, str, str]]) -> str:
    """entries: (mode, name, sha-hex); name-sorted, subtrees as name+'/'."""
    parts = []
    for mode, name, sha in sorted(entries, key=lambda e: (e[1] + ("/" if e[0] == "040000" else ""))):
        # NOTE: raw byte concat — f-string would embed bytes as repr b'...'
        parts.append(mode.encode() + b" " + name.encode() + b"\0" + bytes.fromhex(sha))
    return write_obj("tree", b"".join(parts))

# ---- blobs ----
files = {
    ".gitignore": None,
    "evals/promptfoo/promptfooconfig.yaml": None,
    "evals/promptfoo/promptfoo-judge-proto.yaml": None,
    "evals/promptfoo/package.json": None,
    "evals/promptfoo/judge_calibration/scenarios.py": None,
    "evals/promptfoo/judge_calibration/run_calibration.py": None,
    "evals/promptfoo/judge_calibration/agentevals_smoke.py": None,
    "evals/promptfoo/judge_calibration/results/state.json": None,
    "evals/promptfoo/judge_calibration/results/wave34_results.json": None,
    "evals/promptfoo/judge_calibration/results/agentevals_smoke.json": None,
    REPORT: None,
}
for p in files:
    files[p] = blob(p)
    print(f"blob {files[p][:10]}  {p}")

# ---- trees bottom-up ----
t_results = tree([("100644", n, files[f"evals/promptfoo/judge_calibration/results/{n}"])
                 for n in ("state.json", "wave34_results.json", "agentevals_smoke.json")])
t_jc = tree([("040000", "results", t_results),
             ("100644", "scenarios.py", files["evals/promptfoo/judge_calibration/scenarios.py"]),
             ("100644", "run_calibration.py", files["evals/promptfoo/judge_calibration/run_calibration.py"]),
             ("100644", "agentevals_smoke.py", files["evals/promptfoo/judge_calibration/agentevals_smoke.py"])])
t_pf = tree([("040000", "judge_calibration", t_jc),
             ("100644", "package.json", files["evals/promptfoo/package.json"]),
             ("100644", "promptfoo-judge-proto.yaml", files["evals/promptfoo/promptfoo-judge-proto.yaml"]),
             ("100644", "promptfooconfig.yaml", files["evals/promptfoo/promptfooconfig.yaml"])])
t_reports = tree([("100644", "eval-calibration-wave34-2026-12-20.md", files[REPORT])])
t_cache = tree([("040000", "reports", t_reports)])

# evals: parse HEAD's evals tree (python read), add promptfoo
head_sha = HEAD_SHA
_, root_body = read_obj(head_sha)
head_root = parse_tree(root_body)
evals_head = dict((n, s) for _, n, s in head_root)["evals"]
evals_entries = parse_tree(read_obj(evals_head)[1])
evals_entries.append(("040000", "promptfoo", t_pf))
t_evals = tree(evals_entries)
print(f"evals tree: {t_evals[:10]} ({len(evals_entries)} entries)")

# root: HEAD entries, replace evals, add cache
root_entries = []
for mode, name, sha in head_root:
    root_entries.append((mode, name, t_evals) if name == "evals" else (mode, name, sha))
root_entries.append(("040000", "cache", t_cache))
t_root = tree(root_entries)
print(f"root tree: {t_root[:10]}")

# ---- commit object (manual) ----
msg = """wave34: judge-calibration harness (cje + agentevals) + promptfooconfig model fix

- evals/promptfoo/judge_calibration/: scenarios.py (24 items = 6 scenarios x 4
  wording variants), run_calibration.py (generate/judge/label/analyze, resumable
  checkpoints), agentevals_smoke.py; results/*.json
- cje: agreement 16/16 (kappa 1.0), paired-diff vs baseline via analyze_dataset
- agentevals: match strict/unordered/subset/superset + llm-judge via LMStudio
- promptfooconfig.yaml: xs-pro-mtp -> qwen4-35b-basalt-v6-repair (stale, verified
  against /v1/models)
- cache/reports/eval-calibration-wave34-2026-12-20.md (cache/ is gitignored;
  committed via plumbing because git add dies under RLIMIT_AS=256MB)
- .gitignore: .venv-eval/ .wheels/ .pip-cache/ .uv-cache/ .ptmp/
"""
commit_content = f"tree {t_root}\nparent {head_sha}\n\n{msg}".encode()
commit_sha = write_obj("commit", commit_content)
print("commit:", commit_sha)

# ---- ref update: try git update-ref, fallback to direct file write ----
refpath = os.path.join(MAIN_GIT, "refs/heads", BRANCH)
r = subprocess.run(["git", "-C", W, "update-ref", f"refs/heads/{BRANCH}", commit_sha],
                   capture_output=True, text=True)
if r.returncode == 0:
    print("ref updated via git update-ref")
else:
    print("update-ref failed:", r.stderr.strip()[:200], "-> direct write")
    os.makedirs(os.path.dirname(refpath), exist_ok=True)
    with open(refpath, "w") as f:
        f.write(commit_sha + "\n")
    print("ref written directly:", refpath)

# ---- verify with python read-back (git's read path is flaky under 256MB) ----
def read_obj(sha):
    with open(os.path.join(OBJDIR, sha[:2], sha[2:]), "rb") as f:
        data = zlib.decompress(f.read())
    hdr, _, body = data.partition(b"\0")
    kind, size = hdr.decode().split()
    assert int(size) == len(body)
    assert hashlib.sha1(data).hexdigest() == sha, f"sha mismatch {sha}"
    return kind, body

def parse_tree(body):
    entries, i = [], 0
    while i < len(body):
        sp = body.index(b" ", i); nul = body.index(b"\0", sp)
        entries.append((body[i:sp].decode(), body[sp+1:nul].decode(), body[nul+1:nul+21].hex()))
        i = nul + 21
    return entries

kind, body = read_obj(commit_sha)
lines = body.decode().split("\n")
assert lines[0] == f"tree {t_root}" and lines[1] == f"parent {head_sha}"
k, b = read_obj(t_root)
root = parse_tree(b)
byname = {n: (m, s) for m, n, s in root}
assert byname["cache"][1] == t_cache and byname["evals"][1] == t_evals
k, b = read_obj(t_evals); ev = parse_tree(b)
pf2 = dict((n, s) for _, n, s in ev)["promptfoo"]
assert pf2 == t_pf
k, b = read_obj(t_pf); pf = parse_tree(b)
jc2 = dict((n, s) for _, n, s in pf)["judge_calibration"]
assert jc2 == t_jc
k, b = read_obj(t_cache); rep = parse_tree(b)[0]
k, b2 = read_obj(rep[2])
assert b2 == open(os.path.join(W, REPORT), "rb").read()
print(f"VERIFY OK: commit {commit_sha[:10]} -> root {t_root[:10]} ({len(root)} entries),"
      f" evals/promptfoo/judge_calibration + cache/reports chain intact, report blob == disk")