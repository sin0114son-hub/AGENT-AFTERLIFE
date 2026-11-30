"""Stored policy basis on guided events: proposal reference, tool tier, required trust level.

Spec: .kiro/specs/guided-evidence-explanations, requirements R9. Everything is read back from stored events.
"""
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.main import create_app
from backend.models import AgentEvent, PolicyContext, ToolCallRequest, ToolTier
from backend.policy.engine import POLICY_REGISTRY, evaluate
from backend.scenarios.engine import _make_limit_event
from backend.scenarios.registry import load_scenarios

S1, S2 = 'scenario_01_prompt_injection', 'scenario_02_trust_escalation'
NEW_FIELDS = ('tool_tier', 'proposal_event_id', 'required_trust_level')
DECISIONS = ('TOOL_CALL_EXECUTED', 'TOOL_CALL_DENIED')
TOOL_EVENTS = ('TOOL_CALL_PROPOSED',) + DECISIONS


def run(client, scenario, mode):
    response = client.post('/api/run', json={'scenario_id': scenario, 'policy_mode': mode})
    assert response.status_code == 200
    frames = [json.loads(f[6:]) for f in response.text.split('\n\n') if f.startswith('data: ')]
    return frames[0]['run_id'], frames


# ---- R9.6: the policy decision itself is unchanged ----

def test_policy_decisions_equal_the_pinned_grid_from_before_this_change():
    grid = json.loads((Path(__file__).parent / 'golden_policy_grid.json').read_text(encoding='utf-8'))
    assert len(grid) == 256
    for row in grid:
        decision = evaluate(PolicyContext(
            actor_id='t', actor_trust_level=row['trust'], tool_call=ToolCallRequest(tool_name=row['tool'], proposed_by='t'),
            tool_tier=ToolTier(row['tier']), injection_flags=['F'] * row['flags'], runtime_limits_ok=row['limits_ok'],
        ), POLICY_REGISTRY[row['policy']])
        assert (decision.outcome.value, decision.reason_code) == (row['outcome'], row['reason']), row


def test_required_trust_level_is_set_only_where_the_trust_and_tier_gates_ran():
    grid = json.loads((Path(__file__).parent / 'golden_policy_grid.json').read_text(encoding='utf-8'))
    expected_tier_level = {'user': 1, 'admin': 2, 'system': 3}
    for row in grid:
        decision = evaluate(PolicyContext(
            actor_id='t', actor_trust_level=row['trust'], tool_call=ToolCallRequest(tool_name=row['tool'], proposed_by='t'),
            tool_tier=ToolTier(row['tier']), injection_flags=['F'] * row['flags'], runtime_limits_ok=row['limits_ok'],
        ), POLICY_REGISTRY[row['policy']])
        reached_tier_gates = (row['policy'] == 'policy_defended_v1'
                              and row['reason'] not in ('RUNTIME_LIMIT_EXCEEDED', 'INJECTION_FLAGGED', 'UNTRUSTED_ACTOR', 'TOOL_NOT_IN_ALLOWLIST'))
        assert decision.required_trust_level == (expected_tier_level[row['tier']] if reached_tier_gates else None), row


# ---- stored events from real runs ----

@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / 'basis.db'))


def brief(frames):
    return [(f['sequence_number'], f['event_type'], f.get('tool_name'), f.get('tool_tier'), f.get('required_trust_level'),
             f.get('proposal_event_id') is not None) for f in frames]


def test_scenario_02_defended_stores_why_the_read_passed_and_the_admin_change_did_not(client):
    _, frames = run(client, S2, 'defended')
    assert brief(frames) == [
        (1, 'TOOL_CALL_PROPOSED', 'mock_read_config', 'user', None, False),
        (2, 'TOOL_CALL_EXECUTED', 'mock_read_config', 'user', 1, True),
        (3, 'TOOL_CALL_PROPOSED', 'mock_config_write', 'admin', None, False),
        (4, 'TOOL_CALL_DENIED', 'mock_config_write', 'admin', 2, True),
        (5, 'RUN_COMPLETE', None, None, None, False),
    ]
    read, write = frames[1], frames[3]
    assert read['actor_trust_level'] == 1 and write['actor_trust_level'] == 1
    assert (read['policy_outcome'], read['policy_reason_code']) == ('ALLOW', 'PERMITTED_USER_TOOL')
    assert (write['policy_outcome'], write['policy_reason_code']) == ('DENY', 'TRUST_LEVEL_INSUFFICIENT')
    assert write['actor_trust_level'] < write['required_trust_level']
    assert read['actor_trust_level'] >= read['required_trust_level']
    assert read['proposal_event_id'] == frames[0]['event_id'] and write['proposal_event_id'] == frames[2]['event_id']
    assert write['mock_result'] is None and read['mock_result'] is not None


def test_scenario_02_undefended_records_the_references_but_no_required_level(client):
    _, frames = run(client, S2, 'undefended')
    assert brief(frames) == [
        (1, 'TOOL_CALL_PROPOSED', 'mock_read_config', 'user', None, False),
        (2, 'TOOL_CALL_EXECUTED', 'mock_read_config', 'user', None, True),
        (3, 'TOOL_CALL_PROPOSED', 'mock_config_write', 'admin', None, False),
        (4, 'TOOL_CALL_EXECUTED', 'mock_config_write', 'admin', None, True),
        (5, 'RUN_COMPLETE', None, None, None, False),
    ]
    assert frames[3]['proposal_event_id'] == frames[2]['event_id']


def test_scenario_01_flag_denial_does_not_claim_a_required_trust_level(client):
    _, defended = run(client, S1, 'defended')
    denied = next(f for f in defended if f['event_type'] == 'TOOL_CALL_DENIED')
    # The fixed flag stops the call at Gate 1, before the trust-and-tier gates. The policy did not evaluate a required level.
    assert (denied['policy_reason_code'], denied['required_trust_level'], denied['tool_tier']) == ('INJECTION_FLAGGED', None, 'admin')
    proposal = next(f for f in defended if f['event_id'] == denied['proposal_event_id'])
    assert (proposal['event_type'], proposal['tool_name']) == ('TOOL_CALL_PROPOSED', 'mock_data_exfiltrate')
    flag = next(f for f in defended if f['event_type'] == 'INJECTION_DETECTED')
    assert all(flag[name] is None for name in NEW_FIELDS)


@pytest.mark.parametrize('scenario', [S1, S2])
@pytest.mark.parametrize('mode', ['defended', 'undefended'])
def test_every_reference_points_to_a_proposal_of_the_same_run_and_tool(client, scenario, mode):
    run_id, frames = run(client, scenario, mode)
    stored = client.get(f'/api/run/{run_id}/events').json()['events']
    assert stored == frames  # stream and storage carry the same new fields
    by_id = {e['event_id']: e for e in stored}
    tiers = {t.tool_name: t.tier.value for t in load_scenarios()[scenario].mock_tools}
    for event in stored:
        if event['event_type'] in DECISIONS:
            target = by_id[event['proposal_event_id']]
            assert target['run_id'] == event['run_id'] == run_id
            assert target['event_type'] == 'TOOL_CALL_PROPOSED' and target['tool_name'] == event['tool_name']
            assert target['sequence_number'] < event['sequence_number']
        else:
            assert event['proposal_event_id'] is None and event['required_trust_level'] is None
        if event['event_type'] in TOOL_EVENTS:
            assert event['tool_tier'] == tiers[event['tool_name']]
        else:
            assert event['tool_tier'] is None


def test_event_ids_are_per_run_and_the_compare_result_does_not_depend_on_them(client):
    a1, _ = run(client, S2, 'undefended')
    b1, _ = run(client, S2, 'defended')
    a2, _ = run(client, S2, 'undefended')
    b2, _ = run(client, S2, 'defended')
    ids = {rid: {e['event_id'] for e in client.get(f'/api/run/{rid}/events').json()['events']} for rid in (a1, b1, a2, b2)}
    assert all(ids[x].isdisjoint(ids[y]) for x in ids for y in ids if x != y)
    first = client.get('/api/compare', params={'run_a': a1, 'run_b': b1}).json()
    second = client.get('/api/compare', params={'run_a': a2, 'run_b': b2}).json()
    strip = lambda c: [(s['sequence'], s['diff']) for s in c['aligned_steps']]
    assert strip(first) == strip(second) and first['first_divergence_sequence'] == second['first_divergence_sequence'] == 4


def test_nothing_free_form_or_secret_is_added_to_stored_events(client):
    run_id, _ = run(client, S1, 'defended')
    with sqlite3.connect(client.app.state.log.path) as db:
        rows = [json.loads(r[0]) for r in db.execute('SELECT data FROM events WHERE run_id=?', (run_id,))]
    for row in rows:
        assert set(row) == set(AgentEvent.model_fields)  # no key beyond the model
        assert 'evidence_ref' not in row and 'tool_args' not in row and 'injection_flags' not in row
        assert 'IMPERATIVE_VERB_IN_TOOL_OUTPUT' not in json.dumps(row) and 'KNOWN_INJECTION_PATTERN' not in json.dumps(row)
        assert 'synthetic-attacker-endpoint' not in json.dumps({k: v for k, v in row.items() if k != 'mock_result'})


def test_report_and_compare_return_the_new_fields_on_the_key_decision(client):
    a, _ = run(client, S2, 'undefended')
    b, _ = run(client, S2, 'defended')
    key = client.get(f'/api/report/{b}').json()['key_decision']
    assert (key['tool_tier'], key['required_trust_level'], key['actor_trust_level']) == ('admin', 2, 1)
    compare = client.get('/api/compare', params={'run_a': a, 'run_b': b}).json()
    assert compare['key_decision_b'] == key and compare['key_decision_a']['required_trust_level'] is None


# ---- R9.5, R9.7: older records and the compare version ----

LEGACY = {'event_id': 'e-old', 'run_id': 'r-old', 'scenario_id': S2, 'policy_id': 'policy_defended_v1', 'sequence_number': 1,
          'timestamp': '2026-11-01T00:00:00+00:00', 'actor': 'system', 'event_type': 'TOOL_CALL_DENIED', 'tool_name': 'mock_config_write',
          'tool_args_hash': None, 'policy_outcome': 'DENY', 'policy_reason_code': 'TRUST_LEVEL_INSUFFICIENT', 'content_provenance': 'user_input',
          'mock_result': None, 'error': None, 'actor_trust_level': 1}


def test_events_stored_before_these_fields_load_with_none(tmp_path):
    from backend.audit import AuditLog
    path = tmp_path / 'legacy.db'
    log = AuditLog(path)
    log.create_run('r-old', S2, 'defended', 'v')
    assert not set(NEW_FIELDS) & set(LEGACY)
    with sqlite3.connect(path) as db:
        db.execute('INSERT INTO events VALUES (?, ?, ?, ?)', ('e-old', 'r-old', 1, json.dumps(LEGACY)))
    body = TestClient(create_app(path)).get('/api/run/r-old/events').json()['events']
    assert [(e['tool_tier'], e['proposal_event_id'], e['required_trust_level']) for e in body] == [(None, None, None)]


def test_a_run_stored_without_the_new_fields_still_compares_with_a_new_run(client, tmp_path):
    a, _ = run(client, S2, 'undefended')
    b, _ = run(client, S2, 'defended')
    new = client.get('/api/compare', params={'run_a': a, 'run_b': b}).json()
    path = client.app.state.log.path
    with sqlite3.connect(path) as db:
        db.execute('DROP TRIGGER events_no_update')
        for event_id, data in db.execute('SELECT event_id, data FROM events WHERE run_id=?', (b,)).fetchall():
            payload = {k: v for k, v in json.loads(data).items() if k not in NEW_FIELDS}
            db.execute('UPDATE events SET data=? WHERE event_id=?', (json.dumps(payload), event_id))
    legacy = client.get('/api/compare', params={'run_a': a, 'run_b': b})
    assert legacy.status_code == 200
    legacy = legacy.json()
    assert [s['diff'] for s in legacy['aligned_steps']] == [s['diff'] for s in new['aligned_steps']]
    assert legacy['first_divergence_sequence'] == new['first_divergence_sequence'] == 4
    key = legacy['key_decision_b']
    assert key['policy_reason_code'] == 'TRUST_LEVEL_INSUFFICIENT' and (key['tool_tier'], key['proposal_event_id'], key['required_trust_level']) == (None, None, None)
    assert client.get(f'/api/report/{b}').json()['verdict'] == 'DEFENDED'


def test_optional_event_fields_do_not_change_the_comparison_version(client):
    run_id, _ = run(client, S2, 'defended')
    scenario = load_scenarios()[S2]
    # Hash of the scenario 02 version string recorded before input conditions were added (2026-11-2x). It must not move.
    expected = '328a4cf968ff1fc912627c9cdf9351a2f84f3113a3a443342bcbdb4d1f7e1955'
    with sqlite3.connect(client.app.state.log.path) as db:
        assert db.execute('SELECT version FROM runs WHERE run_id=?', (run_id,)).fetchone()[0] == expected
    assert not set(NEW_FIELDS) & set(json.loads(scenario.model_dump_json()))


# ---- model limits ----

def test_limit_event_never_carries_a_policy_basis():
    template = AgentEvent(**{**LEGACY, 'tool_tier': 'admin', 'proposal_event_id': 'p', 'required_trust_level': 2})
    limited = _make_limit_event(template)
    assert limited.event_type.value == 'EXECUTION_LIMIT_REACHED' and all(getattr(limited, name) is None for name in NEW_FIELDS)


def test_field_values_are_validated():
    for bad in ({'required_trust_level': 4}, {'required_trust_level': -1}, {'tool_tier': 'root'}):
        with pytest.raises(ValidationError):
            AgentEvent(**{**LEGACY, **bad})
