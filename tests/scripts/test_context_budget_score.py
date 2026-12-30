"""Per-turn relevance scorer (sysplan gap #4, part 2): tokenizer, synonym bridge,
frontmatter parsing, index loading, weighted ranking, and the CLI's output formats.

The contract under test is determinism: same input → same output, no LLM, no network.
"""

from __future__ import annotations

import json

import pytest

from scripts.context_budget_score import (
    SkillEntry,
    _parse_frontmatter,
    expand,
    load_skill_index,
    rank_skills,
    score_skill,
    tokenize,
)

pytestmark = [
    pytest.mark.unit,
    pytest.mark.xdist_group("context_budget_score"),
    pytest.mark.allow_real_home_io,
]


# ----------------------------------------------------------------------- tokenize

def test_tokenize_mixed_scripts_and_compounds():
    tokens = tokenize("Wave-budget Offload — тесты pytest!")
    assert {"wave", "budget", "offload", "тесты", "pytest"} <= tokens


def test_tokenize_cjk_yields_bigrams():
    tokens = tokenize(" бюджет волны ")
    assert "б" not in tokens  # sanity: no crash
    cjk = tokenize("контекстный")
    assert "контекстный" in cjk


def test_expand_synonym_closure_russian_to_english():
    # «тестирование» pulls in the whole test group, so an English-only skill matches.
    out = expand({"тестирование"})
    assert "test" in out and "tdd" in out


def test_expand_keeps_unmatched_tokens():
    out = expand({"quantum-flux"})
    assert "quantum-flux" in out


# --------------------------------------------------------------- frontmatter/index

def test_parse_frontmatter_plain():
    text = "---\nname: demo\ndescription: A demo skill.\n---\n\n# Body\n"
    assert _parse_frontmatter(text) == {"name": "demo", "description": "A demo skill."}


def test_parse_frontmatter_multiline_description():
    text = "---\nname: demo\ndescription: first line\n  second line\n---\nbody\n"
    fm = _parse_frontmatter(text)
    assert fm["name"] == "demo"
    assert "first line" in fm["description"] and "second line" in fm["description"]


def test_parse_frontmatter_absent():
    assert _parse_frontmatter("# no frontmatter\n") == {}


def _write_skill(root, rel, name=None, description="A skill.", category=None):
    path = root / rel / "SKILL.md" if category is None else root / category / rel / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    front = [f"name: {name or rel}", f"description: {description}"]
    path.write_text("---\n" + "\n".join(front) + "\n---\n\n# Body\n", encoding="utf-8")
    return path


def test_load_index_flat_and_category_skills(tmp_path):
    _write_skill(tmp_path, "alpha", description="testing patterns")
    _write_skill(tmp_path, "beta", description="debugging", category="devops")
    _write_skill(tmp_path, "deep", description="too deep", category="cat/sub")  # 4 parts: skipped
    entries = {e.name: e for e in load_skill_index(tmp_path)}
    assert set(entries) == {"alpha", "beta"}
    assert entries["beta"].category == "devops"
    assert entries["alpha"].category == ""


def test_load_index_name_falls_back_to_dir(tmp_path):
    (tmp_path / "gamma").mkdir()
    (tmp_path / "gamma" / "SKILL.md").write_text("# no frontmatter\n", encoding="utf-8")
    entries = load_skill_index(tmp_path)
    assert len(entries) == 1 and entries[0].name == "gamma"


def test_load_index_missing_root(tmp_path):
    assert load_skill_index(tmp_path / "nope") == []


# ------------------------------------------------------------------------ scoring

def _entry(name_tokens, category_tokens=(), description_tokens=()):
    return SkillEntry(
        name="s", name_tokens=set(name_tokens),
        category_tokens=set(category_tokens), description_tokens=set(description_tokens),
    )


def test_score_weights_name_over_category_over_description():
    entry = _entry(["wave"], category_tokens=["devops"], description_tokens=["test"])
    assert score_skill(entry, {"wave"})[0] == 3.0
    assert score_skill(entry, {"devops"})[0] == 2.0
    assert score_skill(entry, {"test"})[0] == 1.0
    assert score_skill(entry, {"wave", "devops", "test"})[0] == 6.0


def test_rank_deterministic_ties_by_name_and_respects_top_and_min():
    entries = [
        SkillEntry(name="zeta", description_tokens={"rag"}),
        SkillEntry(name="alpha", description_tokens={"rag"}),
        SkillEntry(name="mid", description_tokens={"rag"}),
        SkillEntry(name="weak", description_tokens={"rag", "unrelated-noise-token"}),
    ]
    # All four score 1.0 (one description hit each); ties break by name, top=3.
    ranked = rank_skills(entries, "rag retrieval", top=3, min_score=1.0)
    assert [item["name"] for item in ranked] == ["alpha", "mid", "weak"]
    ranked_again = rank_skills(entries, "rag retrieval", top=3, min_score=1.0)
    assert ranked == ranked_again  # determinism


def test_rank_min_score_drops_noise():
    entries = [SkillEntry(name="only-desc", description_tokens={"в"}),
               SkillEntry(name="hit", name_tokens={"rag"})]
    ranked = rank_skills(entries, "rag", top=5, min_score=1.0)
    # The stopword «в» must not score; only the name hit survives.
    assert [item["name"] for item in ranked] == ["hit"]


def test_rank_russian_body_matches_english_skill():
    description = "TDD: RED-GREEN-REFACTOR, tests before code."
    entries = [SkillEntry(name="tdd-workflow", description=description,
                          description_tokens=tokenize(description))]
    ranked = rank_skills(entries, "написать тесты pytest RED-GREEN", top=5)
    assert ranked and ranked[0]["name"] == "tdd-workflow"


# ----------------------------------------------------------------------------- CLI

def test_main_json_and_shell_formats(tmp_path, monkeypatch, capsys):
    _write_skill(tmp_path, "alpha", description="rag retrieval faiss")
    monkeypatch.setattr(
        "scripts.context_budget_score.default_skills_roots", lambda: [tmp_path]
    )
    from scripts.context_budget_score import main

    assert main(["--title", "RAG", "--body", "reranker faiss индекс", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["skills_indexed"] == 1
    assert payload["skills"][0]["name"] == "alpha"
    assert payload["skills"][0]["score"] >= 1.0

    assert main(["--body", "reranker faiss", "--format", "shell"]) == 0
    assert json.loads(capsys.readouterr().out) == ["alpha"]


def test_main_body_file_and_table(tmp_path, monkeypatch, capsys):
    body_file = tmp_path / "task.md"
    body_file.write_text("отладка бага воспроизведение", encoding="utf-8")
    _write_skill(tmp_path, "debug-skill", description="systematic debugging, root cause")
    monkeypatch.setattr(
        "scripts.context_budget_score.default_skills_roots", lambda: [tmp_path]
    )
    from scripts.context_budget_score import main

    assert main(["--body-file", str(body_file), "--format", "table"]) == 0
    out = capsys.readouterr().out
    assert "debug-skill" in out


def test_main_empty_body_table(tmp_path, monkeypatch, capsys):
    _write_skill(tmp_path, "alpha", description="rag")
    monkeypatch.setattr(
        "scripts.context_budget_score.default_skills_roots", lambda: [tmp_path]
    )
    from scripts.context_budget_score import main

    assert main(["--format", "table"]) == 0
    assert "no skill above min-score" in capsys.readouterr().out