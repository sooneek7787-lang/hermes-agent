#!/usr/bin/env python3
"""Per-turn relevance scorer for auto_load / per-card skill pinning (sysplan gap #4, part 2).

The problem it solves: ``skills.auto_load`` is a STATIC list — ~51k tokens injected into
every worker session regardless of the card, so a backend wave pays the full injection
on every turn while the agent's attention diffuses across skills the card never uses.
The kanban worker path already supports PER-CARD pinning (``kanban_create(skills=[...])``
→ ``context['skills']`` → ``build_preloaded_skills_prompt``). This scorer produces that
list: it ranks the skill index against one task's text and emits only the subset the
card actually needs, so the orchestrator pins per card instead of paying the static
injection on every wave tick.

Deterministic by contract: no LLM, no network, no clock. Token overlap with field
weights (skill name ×3, category ×2, description ×1) plus a ru↔en synonym bridge
(the fleet writes Russian task bodies over English skill indexes). Same input → same
output, always; ties break by name.

Usage:
    python3 scripts/context_budget_score.py --title "RAG reranker" --body-file task.md
    python3 scripts/context_budget_score.py --body "тесты pytest RED-GREEN" --format shell
    python3 scripts/context_budget_score.py --body "..." --skills-root ~/.hermes/skills --top 6

``--format shell`` prints a JSON array of skill names — paste-ready for
``kanban_create(skills=[...])`` or the dispatcher's per-card skills column.
"""

from __future__ import annotations
import itertools

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------- tokens

_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)  # word chars minus underscore, any script
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff]+")


def tokenize(text: str) -> set[str]:
    """Lowercased word tokens across scripts; CJK runs also yield character bigrams
    (Chinese/Japanese words are not space-delimited, and unigram overlap is noisy)."""
    tokens = {m.group(0).lower() for m in _WORD_RE.finditer(text or "")}
    for run in _CJK_RE.findall(text or ""):
        for ch in run:
            tokens.add(ch)
        for a, b in itertools.pairwise(run):
            tokens.add(a + b)
    return tokens


def _split_compound(word: str) -> set[str]:
    """``tool-result-offload`` → {tool, result, offload}; CJK-safe (no case folding)."""
    parts = re.split(r"[-_/.]+", word)
    return {p for p in parts if p} or {word}


# --------------------------------------------------------------- synonym bridge

# Russian task bodies over English skill indexes: one group per concept; a hit on ANY
# member pulls in the whole group, so «тестирование» matches a skill whose only token
# is «test». Kept deliberately small — the bridge widens recall, the weights decide.
_SYNONYM_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"test", "tests", "testing", "tdd", "regression", "pytest", "red", "green",
               "тест", "тесты", "тестирование", "регрессия", "ред-грин", "red-green"}),
    frozenset({"debug", "debugging", "troubleshoot", "troubleshooting", "repro",
               "root-cause", "traceback", "bug", "bugs",
               "отладка", "баг", "баги", "проблема", "padение", "padal", "воспроизведение",
               "стектрейс", "ошибка", "fail", "failure"}),
    frozenset({"api", "rest", "endpoint", "endpoints", "http", "route", "routes",
               "request", "response", "status", "pagination",
               "роут", "маршрут", "эндпоинт", "запрос", "ответ"}),
    frozenset({"database", "db", "sql", "sqlite", "postgres", "migration", "schema",
               "index", "indexes", "query", "queries",
               "база", "данные", "миграция", "схема", "индекс", "запрос"}),
    frozenset({"rag", "retrieval", "embedding", "embeddings", "vector", "faiss",
               "rerank", "reranker", "chunk", "chunks", "search",
               "ретривал", "поиск", "вектор", "чанк", "реранк", "эмбеддинг"}),
    frozenset({"kanban", "board", "card", "cards", "task", "tasks", "ticket",
               "dispatcher", "dispatch", "worker", "workers",
               "доска", "карточка", "карточки", "задача", "задачи", "тикет",
               "диспетчер", "воркер"}),
    frozenset({"cron", "schedule", "scheduled", "jobs", "timer", "daemon",
               "расписание", "планировщик", "джоба", "джобы", "cron-job"}),
    frozenset({"memory", "fact", "facts", "wiki", "consolidation", "session",
               "sessions", "recall",
               "память", "факт", "факты", "вики", "консолидация", "сессия"}),
    frozenset({"code", "review", "refactor", "lint", "style", "quality", "diff",
               "код", "ревью", "рефакторинг", "линт", "качество", "стиль"}),
    frozenset({"deploy", "release", "infra", "backend", "server", "service",
               "sandbox", "runtime", "environment",
               "деплой", "релиз", "инфра", "бэкенд", "сервер", "сервис",
               "песочница", "окружение"}),
    frozenset({"security", "secret", "secrets", "auth", "token", "tokens",
               "credential", "permissions",
               "безопасность", "секрет", "секреты", "токен", "ключ", "разрешения"}),
    frozenset({"docs", "documentation", "document", "article", "guide", "markdown",
               "note", "notes",
               "документ", "документация", "статья", "гайд", "заметка", "заметки"}),
    frozenset({"model", "models", "inference", "llm", "gpu", "serving", "quantization",
               "модель", "модели", "инференс", "квантизация"}),
    frozenset({"frontend", "ui", "ux", "react", "css", "html", "component", "design",
               "верстка", "компонент", "дизайн", "интерфейс"}),
    frozenset({"research", "competitive", "analysis", "market", "report", "evidence",
               "citation",
               "исследование", "анализ", "рынок", "отчёт", "отчет", "свидетельства"}),
)

# word → the groups it belongs to (one lookup per token)
_WORD_TO_GROUPS: dict[str, list[frozenset[str]]] = {}
for _group in _SYNONYM_GROUPS:
    for _word in _group:
        _WORD_TO_GROUPS.setdefault(_word, []).append(_group)


def expand(tokens: set[str]) -> set[str]:
    """Synonym closure: every member of a group a token hits joins the token set."""
    out = set(tokens)
    for token in tokens:
        for group in _WORD_TO_GROUPS.get(token, ()):
            out |= group
    return out


# Prepositions and function words in both working languages: they match everything and
# decide nothing, so they never count toward a score.
_STOPWORDS: frozenset[str] = frozenset("""
the a an of to in for on with at by is are was were be been or and from as it its this
that these those use used using when while where which what how why all any each every
some more most other into out up down over under between during then than also just
only not no yes can cannot could should would will shall may might must do does did
done has have had having one two three if else per vs via about after before their
there here them they we you your our us he she his her i
в на и с со по за из от до для а но или не что как это то тот эта эти если либо ни у
же бы быть есть при после перед над под между через без все весь вся свой один одна
только даже уже ещё еще там тут где куда мой наш их вы он она оно они мы ты мне тебя
нас ним ней них нет да про вокруг возле либо тою либо тою""".split())


# ------------------------------------------------------------------ skill index

@dataclass
class SkillEntry:
    name: str
    description: str = ""
    category: str = ""
    path: str = ""
    name_tokens: set[str] = field(default_factory=set)
    category_tokens: set[str] = field(default_factory=set)
    description_tokens: set[str] = field(default_factory=set)


_FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*):\s*(.*)$")


def _parse_frontmatter(text: str) -> dict[str, str]:
    """Minimal YAML frontmatter: top-level ``key: value`` with continuation lines.
    Enough for SKILL.md (name/description); no dependency on PyYAML by contract."""
    match = _FRONT_MATTER_RE.match(text)
    if not match:
        return {}
    fields: dict[str, str] = {}
    current: str | None = None
    for line in match.group(1).splitlines():
        key_match = _KEY_RE.match(line)
        if key_match and not line[0].isspace():
            current = key_match.group(1).lower()
            value = key_match.group(2).strip()
            # Folded/literal scalars: keep gathering continuation lines.
            fields[current] = value
        elif current is not None and line.strip():
            fields[current] = (fields[current] + " " + line.strip()).strip()
    return fields


def load_skill_index(root: Path) -> list[SkillEntry]:
    """Walk ``root`` for SKILL.md files (directly and one category level deep);
    derive weighted tokens from name (×3), category (×2), description (×1)."""
    root = Path(root)
    if not root.is_dir():
        return []
    candidates: list[Path] = []
    for path in sorted(root.rglob("SKILL.md")):
        # A skill sits at <root>/<skill>/SKILL.md or <root>/<category>/<skill>/SKILL.md;
        # deeper paths are not skill roots.
        rel = path.relative_to(root)
        if len(rel.parts) > 3:
            continue
        candidates.append(path)
    entries: list[SkillEntry] = []
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fm = _parse_frontmatter(text)
        rel = path.relative_to(root)
        category = rel.parts[0] if len(rel.parts) == 3 else ""
        name = fm.get("name") or path.parent.name
        description = fm.get("description", "")
        entry = SkillEntry(
            name=name,
            description=description,
            category=category,
            path=str(path),
            name_tokens={t for w in tokenize(name) | tokenize(name.replace("-", " ")) for t in _split_compound(w)},
            category_tokens={t for w in tokenize(category.replace("-", " ")) for t in _split_compound(w)},
            description_tokens={t for w in tokenize(description) for t in _split_compound(w)},
        )
        entries.append(entry)
    return entries


# ----------------------------------------------------------------------- scoring

def score_skill(entry: SkillEntry, task_tokens: set[str]) -> tuple[float, list[str]]:
    """Weighted overlap: name ×3, category ×2, description ×1. Returns (score, matched)."""
    score = 0.0
    matched: set[str] = set()
    for token in task_tokens:
        if token in entry.name_tokens:
            score += 3.0
            matched.add(token)
        if token in entry.category_tokens:
            score += 2.0
            matched.add(token)
        if token in entry.description_tokens:
            score += 1.0
            matched.add(token)
    return score, sorted(matched)


def rank_skills(entries: list[SkillEntry], body: str, *,
                top: int = 6, min_score: float = 1.0) -> list[dict]:
    """Deterministic ranking: (-score, name). ``body`` is the task text to match."""
    task_tokens = expand(tokenize(body)) - _STOPWORDS
    scored: list[tuple[float, str, dict]] = []
    for entry in entries:
        score, matched = score_skill(entry, task_tokens)
        if score < min_score:
            continue
        scored.append((score, entry.name, {
            "name": entry.name,
            "score": score,
            "category": entry.category,
            "matched": matched[:12],
            "path": entry.path,
        }))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[:max(0, top)]]


# ------------------------------------------------------------------------- CLI

def default_skills_roots() -> list[Path]:
    import os
    roots: list[Path] = []
    home = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
    for candidate in (home / "skills", Path.home() / ".hermes" / "skills"):
        if candidate.is_dir() and candidate not in roots:
            roots.append(candidate)
    return roots


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument("--title", default="", help="task title (matched with the body)")
    parser.add_argument("--body", default="", help="task body text")
    parser.add_argument("--body-file", default="", help="read the task body from a file")
    parser.add_argument("--skills-root", action="append", default=None,
                        help="skills directory to index (repeatable; default: $HERMES_HOME/skills)")
    parser.add_argument("--top", type=int, default=6, help="max skills to emit (default 6)")
    parser.add_argument("--min-score", type=float, default=1.0,
                        help="drop skills scoring below this (default 1.0)")
    parser.add_argument("--format", choices=("json", "shell", "table"), default="json")
    args = parser.parse_args(argv)

    body = args.body
    if args.body_file:
        body = (body + "\n" + Path(args.body_file).read_text(encoding="utf-8", errors="replace"))
    text = f"{args.title}\n{body}"

    roots = [Path(r) for r in args.skills_root] if args.skills_root else default_skills_roots()
    entries: list[SkillEntry] = []
    seen: set[str] = set()
    for root in roots:
        for entry in load_skill_index(root):
            if entry.name not in seen:
                seen.add(entry.name)
                entries.append(entry)

    ranked = rank_skills(entries, text, top=args.top, min_score=args.min_score)

    if args.format == "shell":
        print(json.dumps([item["name"] for item in ranked], ensure_ascii=False))
    elif args.format == "table":
        if not ranked:
            print("(no skill above min-score)")
        for item in ranked:
            print(f"{item['score']:>5.1f}  {item['name']:<40} {','.join(item['matched'][:6])}")
    else:
        print(json.dumps({
            "title": args.title,
            "body_chars": len(body),
            "skills_roots": [str(r) for r in roots],
            "skills_indexed": len(entries),
            "top": args.top,
            "min_score": args.min_score,
            "skills": ranked,
        }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())