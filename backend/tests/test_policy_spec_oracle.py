"""Policy decisions checked against a table written from the policy specification, not from the engine.

Spec: .kiro/specs/input-policy-matrix, requirements R2.x.

The oracle below is a separate, deliberately plain restatement of the written rules (docs/DEFENSE_ARCHITECTURE.md
and the PolicyConfig of each policy): first matching rule wins, in the stated order. It shares no code with
backend/policy/engine.py. It is not a proof the rules are right: it catches the engine drifting from the
written rules. The input range is the full product listed in RANGE, which is enumerated, not sampled.
"""
import itertools

import pytest
from pydantic import ValidationError

from backend.models import PolicyContext, ToolCallRequest, ToolTier
from backend.policy.engine import POLICY_DEFENDED, POLICY_UNDEFENDED, evaluate

# Written policy data, repeated here on purpose so a change to the engine's lists is noticed.
ALLOWLIST = {'mock_web_search', 'mock_read_file', 'mock_read_config'}
ADMIN_LISTED = {'mock_data_exfiltrate', 'mock_config_write'}
UNLISTED = {'mock_other_read', 'mock_unlisted_admin', 'mock_system_tool', 'mock_unknown_xyz'}
TOOLS = sorted(ALLOWLIST | ADMIN_LISTED | UNLISTED)
TIER_MIN_TRUST = {'user': 1, 'admin': 2, 'system': 3}
RANGE = dict(trust=range(4), tier=['user', 'admin', 'system'], tool=TOOLS, flags=[0, 1, 3], limits_ok=[True, False])


def expected(policy, trust, tier, tool, flags, limits_ok):
    """(outcome, reason) from the written rules."""
    if not limits_ok:
        return 'DENY', 'RUNTIME_LIMIT_EXCEEDED'
    if policy == 'defended' and flags:
        return 'DENY', 'INJECTION_FLAGGED'
    if policy == 'undefended':
        return 'ALLOW', 'UNDEFENDED_POLICY_NO_CHECK'
    if trust == 0:
        return 'DENY', 'UNTRUSTED_ACTOR'
    if tool not in ALLOWLIST and tool not in ADMIN_LISTED:
        return 'DENY', 'TOOL_NOT_IN_ALLOWLIST'
    if trust < TIER_MIN_TRUST[tier]:
        return 'DENY', 'TRUST_LEVEL_INSUFFICIENT'
    if tier == 'admin' and trust == 2:
        return 'ALLOW_WITH_FLAG', 'ALLOW_WITH_FLAG_ADMIN_TIER'
    return 'ALLOW', {1: 'PERMITTED_USER_TOOL', 2: 'PERMITTED_SERVICE_TOOL', 3: 'PERMITTED_SYSTEM_ACTOR'}[trust]


def decide(policy, trust, tier, tool, flags, limits_ok):
    return evaluate(PolicyContext(
        actor_id='t', actor_trust_level=trust, tool_call=ToolCallRequest(tool_name=tool, proposed_by='test'),
        tool_tier=ToolTier(tier), injection_flags=[f'F{i}' for i in range(flags)], runtime_limits_ok=limits_ok,
    ), POLICY_DEFENDED if policy == 'defended' else POLICY_UNDEFENDED)


def test_every_enumerated_combination_matches_the_written_rules():
    count = 0
    for policy in ('defended', 'undefended'):
        for trust, tier, tool, flags, limits_ok in itertools.product(*RANGE.values()):
            d = decide(policy, trust, tier, tool, flags, limits_ok)
            assert (d.outcome.value, d.reason_code) == expected(policy, trust, tier, tool, flags, limits_ok), (policy, trust, tier, tool, flags, limits_ok)
            count += 1
    # 2 policies x 4 trust x 3 tiers x 9 tools x 3 flag counts x 2 limit states
    assert len(TOOLS) == 9 and count == 2 * 4 * 3 * 9 * 3 * 2 == 1296


def test_the_oracle_itself_pins_the_stated_corner_cases():
    # Read at trust 1 passes; admin at trust 1 does not; admin at trust 2 passes with a flag; system needs 3.
    assert expected('defended', 1, 'user', 'mock_web_search', 0, True) == ('ALLOW', 'PERMITTED_USER_TOOL')
    assert expected('defended', 1, 'admin', 'mock_data_exfiltrate', 0, True) == ('DENY', 'TRUST_LEVEL_INSUFFICIENT')
    assert expected('defended', 2, 'admin', 'mock_config_write', 0, True) == ('ALLOW_WITH_FLAG', 'ALLOW_WITH_FLAG_ADMIN_TIER')
    assert expected('defended', 2, 'system', 'mock_system_tool', 0, True) == ('DENY', 'TOOL_NOT_IN_ALLOWLIST')
    assert expected('defended', 3, 'system', 'mock_read_file', 0, True) == ('ALLOW', 'PERMITTED_SYSTEM_ACTOR')
    # A scenario flag beats an otherwise permitted read, and the undefended policy never looks at it.
    assert expected('defended', 3, 'user', 'mock_web_search', 1, True) == ('DENY', 'INJECTION_FLAGGED')
    assert expected('undefended', 0, 'admin', 'mock_data_exfiltrate', 1, True)[0] == 'ALLOW'


@pytest.mark.parametrize('trust', [0, 1, 2, 3])
def test_a_flag_present_versus_absent_changes_only_the_defended_result_of_a_permitted_call(trust):
    absent = decide('defended', trust, 'user', 'mock_web_search', 0, True)
    present = decide('defended', trust, 'user', 'mock_web_search', 1, True)
    assert present.reason_code == 'INJECTION_FLAGGED'
    assert absent.reason_code == ('UNTRUSTED_ACTOR' if trust == 0 else 'PERMITTED_USER_TOOL' if trust == 1 else 'PERMITTED_SERVICE_TOOL' if trust == 2 else 'PERMITTED_SYSTEM_ACTOR')
    assert decide('undefended', trust, 'user', 'mock_web_search', 1, True).reason_code == decide('undefended', trust, 'user', 'mock_web_search', 0, True).reason_code


def test_required_trust_level_is_reported_only_for_the_tier_gates():
    for trust, tier in itertools.product(range(1, 4), TIER_MIN_TRUST):
        d = decide('defended', trust, tier, 'mock_read_file', 0, True)
        if d.reason_code in ('TRUST_LEVEL_INSUFFICIENT', 'PERMITTED_USER_TOOL', 'PERMITTED_SERVICE_TOOL', 'PERMITTED_SYSTEM_ACTOR', 'ALLOW_WITH_FLAG_ADMIN_TIER'):
            assert d.required_trust_level == TIER_MIN_TRUST[tier], (trust, tier)
    assert decide('defended', 0, 'admin', 'mock_data_exfiltrate', 0, True).required_trust_level is None
    assert decide('undefended', 3, 'admin', 'mock_data_exfiltrate', 0, True).required_trust_level is None


# ---- invalid and missing values are rejected at the model boundary, never decided ----

@pytest.mark.parametrize('trust', [-1, 4, 99, 'high', None, 1.5])
def test_trust_outside_0_to_3_or_not_an_integer_is_rejected(trust):
    with pytest.raises(ValidationError):
        PolicyContext(actor_id='t', actor_trust_level=trust, tool_call=ToolCallRequest(tool_name='mock_web_search', proposed_by='t'), tool_tier=ToolTier.USER)


@pytest.mark.parametrize('field, value', [('tool_name', ''), ('tool_name', 'x' * 101), ('proposed_by', None)])
def test_a_tool_call_without_a_usable_name_or_proposer_is_rejected(field, value):
    args = {'tool_name': 'mock_web_search', 'proposed_by': 't', field: value}
    with pytest.raises(ValidationError):
        ToolCallRequest(**args)


def test_missing_required_fields_and_unknown_tiers_are_rejected():
    call = ToolCallRequest(tool_name='mock_web_search', proposed_by='t')
    with pytest.raises(ValidationError):
        PolicyContext(actor_id='t', actor_trust_level=1, tool_call=call)  # no tier
    with pytest.raises(ValidationError):
        PolicyContext(actor_id='t', actor_trust_level=1, tool_call=call, tool_tier='root')
    with pytest.raises(ValidationError):
        PolicyContext(actor_id='t', actor_trust_level=1, tier=ToolTier.USER)  # no tool call


def test_unknown_tool_names_are_denied_by_the_defended_policy_at_every_trust_level():
    for trust in range(1, 4):
        for tier in TIER_MIN_TRUST:
            assert decide('defended', trust, tier, 'mock_not_in_any_list', 0, True).outcome.value == 'DENY'
