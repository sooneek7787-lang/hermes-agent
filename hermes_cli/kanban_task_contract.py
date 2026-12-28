"""Task contract: the ``## TASK CONTRACT`` body section every dispatched card carries.

Origin: sysplan gap #2 (Hermes + Loop Engineering) — goal = acceptance criteria
before start. Broad "explore everything" dispatches burned 8–22 min of worker
slot: the child did not know the acceptance criteria or the artifact's fallback
paths and, hitting its cap, returned nothing. The contract (template: vault
``_Hermes/Wiki/templates/task-contract.md``):

- ``OUTPUT:``     — artifact is a file on disk (absolute path), not a thread string;
- ``ACCEPTANCE:`` — verifiable criteria a reviewer can check;
- ``BRIEF:``      — pre-studied facts (paths, commands, context) so the child
  spends no turn scouting the known.

The dispatcher's ready lane enforces presence before claiming
(``kanban_db_dispatch._dispatch_lane_task``): a card without a contract is
routed to ``triage`` so the specify profile or the orchestrator fleshes it out.
Stdlib-only, like :mod:`hermes_cli.kanban_constants`.
"""

from __future__ import annotations

import re

CONTRACT_MARKER = "## TASK CONTRACT"

# Fields the gate requires. BRIEF is encouraged by the template but not gated:
# OUTPUT+ACCEPTANCE make a card dispatchable; the rest is quality, not
# eligibility.
REQUIRED_FIELDS = ("OUTPUT:", "ACCEPTANCE:")

# Labels that bound a field's value when scanning continuation lines.
_LABELS = REQUIRED_FIELDS + ("BRIEF:",)


def has_task_contract(body: object, *, decomposed_child: bool = False) -> bool:
    """True when ``body`` carries a ``## TASK CONTRACT`` section with both
    required fields filled — same-line value, or a non-empty continuation
    line before the next label/heading. When the marker occurs more than
    once, every section is checked and a single valid one is enough (stale
    heading at the top plus the contract appended below, card t_485c49f0).

    ``decomposed_child`` exempts cards the kanban auto-decomposer fanned out
    from a triage root: their ``created`` event carries ``from_decompose_of``
    and the LLM already wrote the decomposition brief. Without the exemption
    every child fails the gate, gets re-routed to triage, and is decomposed
    again — an unbounded child-generation loop (observed 25.12–27.12: 2571
    contract-less cards in ~29h).
    """
    if decomposed_child:
        return True
    if not body or not isinstance(body, str):
        return False
    if CONTRACT_MARKER not in body:
        return False
    # The marker can occur more than once in a body: a stale heading at the
    # top plus the contract appended further down (observed 28.12 on card
    # t_485c49f0). Scan the section after EVERY occurrence; True when any
    # one of them carries both required fields.
    for part in body.split(CONTRACT_MARKER)[1:]:
        # The next top-level heading ends the contract section.
        section = re.split(r"^## ", part, maxsplit=1, flags=re.MULTILINE)[0]
        lines = []
        for raw in section.splitlines():
            s = raw.strip()
            if s[:1] in ("-", "*", "+"):  # list-marker form: "- OUTPUT: ..."
                s = s[1:].strip()
            lines.append(s)
        if all(_field_filled(lines, label) for label in REQUIRED_FIELDS):
            return True
    return False


def _field_filled(lines: list[str], label: str) -> bool:
    upper = label.upper()
    for i, line in enumerate(lines):
        if not line.upper().startswith(upper):
            continue
        rest = line.split(":", 1)[1].strip()
        if rest:
            return True
        # Value may continue on following lines until the next label or heading.
        for nxt in lines[i + 1:]:
            if nxt.upper().startswith(_LABELS) or nxt.startswith("#"):
                break
            if nxt:
                return True
        return False
    return False