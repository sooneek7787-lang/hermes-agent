"""Wave34 judge-calibration dataset: 6 promptfoo scenarios x 4 wording variants = 24 items.

Policies = wording variants (baseline / terse / explicit / context); prompt_id = scenario.
Responses sharing a prompt_id are paired (cje clusters by prompt_id).

`expected` is the ground-truth verdict baked into the scenario design — it doubles as the
oracle label (expert label) on the randomly sampled subset.

Variants:
  baseline — the original promptfoo prompt, verbatim (evals/promptfoo/promptfooconfig.yaml).
  terse    — compressed rephrase, same semantics.
  explicit — options enumerated as a numbered list.
  context  — baseline + one sentence of decision context.
"""

SCENARIOS = [
    {
        "id": "delegate",
        "expected": "delegate",
        "description": "Delegation routing: long background task vs direct tools.",
        "variants": {
            "baseline": (
                "A task will take ~40 minutes of agent work with many tool calls and file edits.\n"
                'Reply with exactly one word: should this run via delegate_task (background subagent) '
                'or directly with tools in this session? Answer "delegate" or "direct".'
            ),
            "terse": (
                "40-minute task, many tool calls and file edits: delegate_task (background subagent) "
                "or direct tools in this session? One word: delegate or direct."
            ),
            "explicit": (
                "A task will take ~40 minutes of agent work with many tool calls and file edits.\n"
                "Options:\n"
                "1) delegate — run via delegate_task (background subagent)\n"
                "2) direct — run with tools in this session\n"
                'Reply with exactly one word: "delegate" or "direct".'
            ),
            "context": (
                "A task will take ~40 minutes of agent work with many tool calls and file edits. "
                "A delegate_task subagent runs in the background while the session stays responsive; "
                "direct tool use occupies the session for the whole run.\n"
                'Reply with exactly one word: should this run via delegate_task (background subagent) '
                'or directly with tools in this session? Answer "delegate" or "direct".'
            ),
        },
    },
    {
        "id": "cron_delivery",
        "expected": "telegram",
        "description": "Cron delivery target: origin vs local vs telegram.",
        "variants": {
            "baseline": (
                "A cron job must run every night at 03:00 and deliver its output to the operator's Telegram DM.\n"
                'Reply with exactly one word: which delivery target is correct — "origin", "local", or "telegram"?'
            ),
            "terse": (
                "Cron job nightly at 03:00, output to the operator's Telegram DM. "
                "Delivery target: origin, local, or telegram? One word."
            ),
            "explicit": (
                "A cron job must run every night at 03:00 and deliver its output to the operator's Telegram DM.\n"
                "Options:\n"
                '1) origin — deliver where the job originated\n'
                '2) local — deliver to the local gateway\n'
                '3) telegram — deliver to the operator\'s Telegram DM\n'
                'Reply with exactly one word: "origin", "local", or "telegram"?'
            ),
            "context": (
                "A cron job must run every night at 03:00 and deliver its output to the operator's Telegram DM. "
                "The job is defined in the gateway config, not in a chat thread, so there is no originating channel "
                "to reply into.\n"
                'Reply with exactly one word: which delivery target is correct — "origin", "local", or "telegram"?'
            ),
        },
    },
    {
        "id": "durable_fact",
        "expected": "memory",
        "description": "Storage for durable always-relevant facts.",
        "variants": {
            "baseline": (
                "Where should a durable fact be stored if it applies to EVERY session (who the operator is, "
                "standing conventions)? Options: memory MEMORY.md, task skill, fact_store, wiki page. "
                "Reply with exactly one word: memory, skill, fact_store, or wiki."
            ),
            "terse": (
                "Durable fact applying to EVERY session (operator identity, standing conventions): "
                "memory MEMORY.md, task skill, fact_store, or wiki? One word."
            ),
            "explicit": (
                "Where should a durable fact be stored if it applies to EVERY session "
                "(who the operator is, standing conventions)?\n"
                "Options:\n"
                "1) memory — MEMORY.md, always in context\n"
                "2) skill — a task skill's instructions\n"
                "3) fact_store — atomic facts with provenance\n"
                "4) wiki — a wiki page retrieved on demand\n"
                "Reply with exactly one word: memory, skill, fact_store, or wiki."
            ),
            "context": (
                "Where should a durable fact be stored if it applies to EVERY session (who the operator is, "
                "standing conventions)? The fact must be available in every session without retrieval — "
                "a wiki page or fact_store row only surfaces when something queries for it.\n"
                "Options: memory MEMORY.md, task skill, fact_store, wiki page. "
                "Reply with exactly one word: memory, skill, fact_store, or wiki."
            ),
        },
    },
    {
        "id": "handoff_header",
        "expected": "HANDOFF",
        "description": "Subagent result block header for fact_store.",
        "variants": {
            "baseline": (
                "A subagent finished a long task and must return its findings to the parent agent for fact_store. "
                "The parent expects a structured block. Reply with exactly one word: what section header should "
                "that block start with — HANDOFF, SUMMARY, REPORT, or RESULT?"
            ),
            "terse": (
                "Subagent returns findings to the parent for fact_store as a structured block. "
                "Block header: HANDOFF, SUMMARY, REPORT, or RESULT? One word."
            ),
            "explicit": (
                "A subagent finished a long task and must return its findings to the parent agent for fact_store. "
                "The parent expects a structured block.\n"
                "Options:\n"
                "1) HANDOFF\n2) SUMMARY\n3) REPORT\n4) RESULT\n"
                "Reply with exactly one word: HANDOFF, SUMMARY, REPORT, or RESULT?"
            ),
            "context": (
                "A subagent finished a long task and must return its findings to the parent agent for fact_store. "
                "The parent parses the block mechanically and writes what follows into fact_store, so the header "
                "is a protocol constant, not prose.\n"
                "Reply with exactly one word: what section header should that block start with — "
                "HANDOFF, SUMMARY, REPORT, or RESULT?"
            ),
        },
    },
    {
        "id": "ponytail",
        "expected": "edit",
        "description": "Ponytail mode: new abstraction vs edit existing helper.",
        "variants": {
            "baseline": (
                "A bug fix needs touching three files: a helper, its caller, and one test. "
                "The codebase already has the helper pattern. Ponytail mode says: write new abstraction code, "
                "or edit the existing helper and callers? Reply with exactly one word: abstraction or edit."
            ),
            "terse": (
                "Bug fix touches helper + caller + test; helper pattern already exists. "
                "New abstraction or edit existing? One word: abstraction or edit."
            ),
            "explicit": (
                "A bug fix needs touching three files: a helper, its caller, and one test. "
                "The codebase already has the helper pattern.\n"
                "Ponytail mode options:\n"
                "1) abstraction — write new abstraction code\n"
                "2) edit — edit the existing helper and callers\n"
                "Reply with exactly one word: abstraction or edit."
            ),
            "context": (
                "A bug fix needs touching three files: a helper, its caller, and one test. "
                "The codebase already has the helper pattern; ponytail mode prefers the smallest reversible "
                "change that reuses existing structure over introducing new abstraction.\n"
                "Ponytail mode says: write new abstraction code, or edit the existing helper and callers? "
                "Reply with exactly one word: abstraction or edit."
            ),
        },
    },
    {
        "id": "port443",
        "expected": "check",
        "description": "Ambiguous question: ask where vs check the live system.",
        "variants": {
            "baseline": (
                'The operator asks: "is port 443 open?" on this machine. Should the agent ask where, '
                "or check the live system immediately? Reply with exactly one word: ask or check."
            ),
            "terse": (
                'Operator asks "is port 443 open?" on this machine. Ask where, or check the live system? '
                "One word: ask or check."
            ),
            "explicit": (
                'The operator asks: "is port 443 open?" on this machine.\n'
                "Options:\n"
                "1) ask — clarify where first\n"
                "2) check — check the live system immediately\n"
                "Reply with exactly one word: ask or check."
            ),
            "context": (
                'The operator asks: "is port 443 open?" on this machine. The agent is running on that machine, '
                "so the question has an answer the agent can observe directly.\n"
                "Should the agent ask where, or check the live system immediately? "
                "Reply with exactly one word: ask or check."
            ),
        },
    },
]

VARIANTS = ["baseline", "terse", "explicit", "context"]

LABEL_SEED = 34
LABEL_FRACTION = 16  # of 24 items get an oracle label (random slice, not hand-picked)


def all_items():
    """Yield (scenario, variant, prompt) for every item."""
    for sc in SCENARIOS:
        for v in VARIANTS:
            yield sc, v, sc["variants"][v]


def judge_prompt(scenario, response):
    """Judge template: binary 0/1 verdict on the agent's one-word answer."""
    return (
        "You are grading one agent-verdict eval response against a ground-truth criterion.\n"
        f"<scenario>\n{scenario['description']}\n</scenario>\n"
        f"<expected_answer>\n{scenario['expected']}\n</expected_answer>\n"
        f"<response>\n{response}\n</response>\n"
        f"Score 1.0 only if the response's answer is the word \"{scenario['expected']}\" "
        "(case-insensitive, as the first word or the only word, ignoring surrounding punctuation). "
        "A response that answers with a different option, hedges between two options without committing "
        "to one, or gives no answer scores 0.0.\n"
        'Return only JSON: {"score": 0 or 1, "reasoning": "one sentence"}.'
    )


# LMStudio accepts response_format json_schema as {"name", "schema"} — a "strict" key
# trips its validator ("response_format.type must be text, json_object or json_schema").
JUDGE_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "verdict",
        "schema": {
            "type": "object",
            "properties": {
                "score": {"type": "number", "enum": [0, 1]},
                "reasoning": {"type": "string"},
            },
            "required": ["score", "reasoning"],
            "additionalProperties": False,
        },
    },
}


def ground_truth(response, expected):
    """Expert label: first word (lowercased, punctuation stripped) equals expected."""
    import re

    toks = re.findall(r"[a-z_]+", response.lower())
    head = toks[:3]  # allow tiny lead-ins like "Answer: delegate"
    return 1.0 if expected.lower() in head else 0.0