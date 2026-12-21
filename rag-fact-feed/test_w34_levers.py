"""Wave-34 lever self-check (assert-based): GroupRank fusion + E2Rank blend.

Run: env -u PYTHONPATH -u PYTHONHOME PYTHONNOUSERSITE=1 \
  ~/.hermes/venv-rag/bin/python rag-fact-feed/test_w34_levers.py
"""
import importlib.util
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.expanduser("~/.hermes/scripts"))  # rag_config + rag_config.json

spec = importlib.util.spec_from_file_location(
    "obsidian_rag_w34", os.path.join(HERE, "obsidian_rag.py"))
rag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rag)


def rec(raw, score, cid="1"):
    return {"raw_score": raw, "score": score, "file": "f.md", "heading": "h",
            "text": "t", "context": "ctx", "chunk_id": cid}


# --- GroupRank v2: reorder-preserving (fused-порядок × baseline-мультисет скорów) --------
os.environ["RAG_GROUPRANK_W"] = "0.6"
results = [rec(0.9, 0.5), rec(0.5, 0.6), rec(0.7, 0.7), rec(0.1, 0.2), rec(0.3, 0.4)]
# rerank-ранги (desc by raw): 0.9→0, 0.7→1, 0.5→2, 0.3→3, 0.1→4  ⇒ rer_rank = [0,2,1,4,3]
# fused (w=0.6): i0=0, i2=-0.855, i1=-0.936, i4=-1.476, i3=-1.525
#   ⇒ fused-порядок [0, 2, 1, 4, 3]
# baseline-скоры desc: [0.7, 0.6, 0.5, 0.4, 0.2] ⇒ i0→0.7, i2→0.6, i1→0.5, i4→0.4, i3→0.2
raw_before = [r["raw_score"] for r in results]
scores_before = sorted((r["score"] for r in results), reverse=True)
rag._grouprank_fuse(results)
assert [r["score"] for r in results] == [0.7, 0.5, 0.6, 0.2, 0.4], [r["score"] for r in results]
assert sorted((r["score"] for r in results), reverse=True) == scores_before, "multiset preserved"
assert [r["raw_score"] for r in results] == raw_before, "raw_score must not change"

# w=1.0 → чисто rerank-канал: fused-порядок [0,2,1] получает скоры desc
os.environ["RAG_GROUPRANK_W"] = "1.0"
results2 = [rec(0.9, 0.1), rec(0.5, 0.2), rec(0.7, 0.3)]
rag._grouprank_fuse(results2)
# i0 (fused 0)→0.3; i2 (fused -0.693, ранг 1)→0.2; i1 (fused -1.099, ранг 2)→0.1
assert [r["score"] for r in results2] == [0.3, 0.1, 0.2], [r["score"] for r in results2]
os.environ.pop("RAG_GROUPRANK_W")

# --- E2Rank: pool top-K, парсинг номеров (дубликаты/OOB отбрасываются), blend, сбой ----
class FakeResp:
    def __init__(self, content):
        self._c = content

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": self._c}}]}


calls = []


def fake_post(url, payload, timeout=None):
    calls.append((url, payload))
    return FakeResp("3, 1, 99, 3")  # 99 вне пула, дубль 3 → order = [3, 1]


rag._post_with_deadline = fake_post
os.environ["RAG_E2RANK_K"] = "10"
os.environ["RAG_E2RANK_W"] = "0.5"
results3 = [rec(0.0, round(0.95 - i * 0.05, 2)) for i in range(12)]
before3 = [r["score"] for r in results3]
rag._e2rank_blend("тестовый вопрос", results3)
assert len(calls) == 1, "exactly one chat call"
# pool = первые 10 (уже desc); order [3,1]: pool[2]→e2=1.0, pool[0]→e2=0.5
assert abs(results3[2]["score"] - round(0.5 * before3[2] + 0.5 * 1.0, 4)) < 1e-3
assert abs(results3[0]["score"] - round(0.5 * before3[0] + 0.5 * 0.5, 4)) < 1e-3
assert results3[1]["score"] == before3[1], "unselected pool member untouched"
assert results3[11]["score"] == before3[11], "outside top-K untouched"

# сбой канала → baseline-ранжирование, без исключения
def fake_fail(url, payload, timeout=None):
    raise RuntimeError("llm down")


rag._post_with_deadline = fake_fail
before4 = [r["score"] for r in results3]
rag._e2rank_blend("другой вопрос", results3)
assert [r["score"] for r in results3] == before4, "failure must leave scores unchanged"

# --- OFF = побайтово baseline: call-sites гейтятся env-ом ( smoke через исходники ) -----
src = open(os.path.join(HERE, "obsidian_rag.py"), encoding="utf-8").read()
assert 'os.environ.get("RAG_GROUPRANK") == "1"' in src
assert 'os.environ.get("RAG_E2RANK", "1") == "1"' in src  # promoted default ON
assert 'os.environ.get("RAG_GROUPRANK_W", "0.6")' in src
assert 'os.environ.get("RAG_E2RANK_W", "0.5")' in src

print("OK: GroupRank + E2Rank self-check passed")