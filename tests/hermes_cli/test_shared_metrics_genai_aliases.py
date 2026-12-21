"""Wave 21: gen_ai semantic-convention aliases stay bound to the shared-metric contract.

Re-applied in wave 35: the wave-34 merge dropped this file together with the
GEN_AI_ATTR_ALIASES block in the contract; both are back, plus span-side
operation.name aliases in agent/monitoring/otlp_exporter.py."""

from __future__ import annotations

from hermes_cli.observability.shared_metrics_contract import (
    COUNTER_METRICS,
    GEN_AI_ATTR_ALIASES,
    MODEL_TOKENS_METRIC,
    TOKEN_TYPES,
    _IDENTIFIER_FIELDS,
    _METRIC_FIELDS,
    gen_ai_usage_aliases,
)


def test_aliases_point_at_real_contract_entries():
    for alias, (metric, field) in GEN_AI_ATTR_ALIASES.items():
        assert alias.startswith("gen_ai."), alias
        assert metric in COUNTER_METRICS, alias
        if metric == MODEL_TOKENS_METRIC:
            # token types are values of the token_type dimension, not field names
            assert field in TOKEN_TYPES or field in _IDENTIFIER_FIELDS[metric], alias
        else:
            assert field in _METRIC_FIELDS[metric], alias


def test_usage_alias_view_returns_only_genai_usage_names():
    amounts = {"input": 5, "output": 3, "cache_read": 1}
    view = gen_ai_usage_aliases(amounts)
    assert view == {"gen_ai.usage.input_tokens": 5, "gen_ai.usage.output_tokens": 3}