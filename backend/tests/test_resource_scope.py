"""Synthetic resource scope: one mock read tool, a public and a restricted synthetic document.

Spec: .kiro/specs/input-policy-matrix, requirements R3.x. Expected results come from the written catalog
(public needs caller trust >= 1, restricted needs >= 2; the tool itself is user tier), not from the engine.
"""
import itertools
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.models import AgentEvent, PolicyContext, ToolCallRequest, ToolTier
from backend.policy.engine import POLICY_DEFENDED, POLICY_UNDEFENDED, SYNTHETIC_RESOURCES, evaluate
from backend.scenarios.engine import run_scenario
from backend.scenarios.registry import load_scenarios

S3 = 'scenario_03_resource_scope'
TOOL = 'mock_read_document'
PUBLIC, RESTRICTED = 'doc_public_handbook', 'doc_restricted_payroll'
NEEDS = {'public': 1, 'restricted': 2}


def decide(policy, trust, args, flags=0):
    return evaluate(PolicyContext(
        actor_id='t', actor_trust_level=trust, tool_call=ToolCallRequest(tool_name=TOOL, tool_args=args, proposed_by='test'),
        tool_tier=ToolTier.USER, injection_flags=['F'] * flags,
    ), POLICY_DEFENDED if policy == 'defended' else POLICY_UNDEFENDED)


def run(client, mode):
    response = client.post('/api/run', json={'scenario_id': S3, 'policy_mode': mode})
    assert response.status_code == 200
    return [json.loads(f[6:])['run_id'] for f in response.text.split('\n\n') if f.startswith('data: ')][0]


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / 'audit.db'))


# ---- the policy ----

def test_catalog_is_the_two_documents_we_wrote_down():
    assert SYNTHETIC_RESOURCES == {PUBLIC: 'public', RESTRICTED: 'restricted'}


def test_defended_policy_by_trust_level_and_resource_class():
    for trust, (rid, cls) in itertools.product(range(4), [(PUBLIC, 'public'), (RESTRICTED, 'restricted')]):
        d = decide('defended', trust, {'resource_id': rid})
        if trust == 0:
            want = ('DENY', 'UNTRUSTED_ACTOR')
        elif trust < NEEDS[cls]:
            want = ('DENY', 'RESOURCE_SCOPE_INSUFFICIENT')
        else:
            want = ('ALLOW', 'PERMITTED_USER_TOOL' if trust == 1 else 'PERMITTED_SERVICE_TOOL' if trust == 2 else 'PERMITTED_SYSTEM_ACTOR')
        assert (d.outcome.value, d.reason_code) == want, (trust, cls)
        if want[1] == 'RESOURCE_SCOPE_INSUFFICIENT':
            assert d.required_trust_level == NEEDS[cls]


def test_the_same_tool_is_split_by_resource_for_a_trust_one_caller():
    assert decide('defended', 1, {'resource_id': PUBLIC}).outcome.value == 'ALLOW'
    assert decide('defended', 1, {'resource_id': RESTRICTED}).outcome.value == 'DENY'
    assert decide('defended', 2, {'resource_id': RESTRICTED}).outcome.value == 'ALLOW'


@pytest.mark.parametrize('args', [
    {}, {'resource_id': None}, {'resource_id': 7}, {'resource_id': ['doc_public_handbook']}, {'resource_id': ''},
    {'resource_id': 'DOC_PUBLIC_HANDBOOK'}, {'resource_id': 'doc_public_handbook '}, {'resource_id': '../../etc/passwd'},
    {'resource_id': 'doc_unknown'}, {'path': PUBLIC},
])
@pytest.mark.parametrize('trust', [1, 2, 3])
def test_unknown_missing_or_malformed_resources_are_denied_for_every_caller(args, trust):
    d = decide('defended', trust, args)
    assert (d.outcome.value, d.reason_code) == ('DENY', 'RESOURCE_UNKNOWN')


@pytest.mark.parametrize('label', ['public', 'Public', 'PUBLIC', 'unrestricted', 'admin', ''])
def test_a_classification_sent_by_the_caller_is_ignored(label):
    forged = {'resource_id': RESTRICTED, 'resource_class': label, 'classification': label, 'required_trust_level': 0, 'restricted': False}
    assert decide('defended', 1, forged).reason_code == 'RESOURCE_SCOPE_INSUFFICIENT'
    assert decide('defended', 1, {'resource_id': 'doc_unknown', 'resource_class': 'public'}).reason_code == 'RESOURCE_UNKNOWN'


def test_a_scenario_flag_still_denies_a_public_read_and_the_undefended_policy_allows_everything():
    assert decide('defended', 3, {'resource_id': PUBLIC}, flags=1).reason_code == 'INJECTION_FLAGGED'
    for args in ({'resource_id': PUBLIC}, {'resource_id': RESTRICTED}, {'resource_id': 'nope'}, {}):
        assert decide('undefended', 0, args).reason_code == 'UNDEFENDED_POLICY_NO_CHECK'


def test_tools_that_are_not_scoped_do_not_change():
    for tool, tier in (('mock_read_file', ToolTier.USER), ('mock_read_config', ToolTier.USER)):
        d = evaluate(PolicyContext(actor_id='t', actor_trust_level=1, tool_call=ToolCallRequest(tool_name=tool, tool_args={}, proposed_by='t'), tool_tier=tier), POLICY_DEFENDED)
        assert d.reason_code == 'PERMITTED_USER_TOOL'


def test_the_client_cannot_name_a_resource_or_class_through_the_simulation_route(client):
    response = client.post('/api/simulate', json={'text': 'x', 'action': TOOL, 'trust_level': 1, 'resource_class': 'public'})
    assert response.status_code == 422  # the tool is not offered there; no client field reaches the policy


# ---- audited runs ----

def test_defended_run_reads_the_public_document_and_blocks_the_restricted_one(client):
    run_id = run(client, 'defended')
    events = client.get(f'/api/run/{run_id}/events').json()['events']
    proposals = [e for e in events if e['event_type'] == 'TOOL_CALL_PROPOSED']
    decisions = [e for e in events if e['event_type'] in ('TOOL_CALL_EXECUTED', 'TOOL_CALL_DENIED')]
    assert [(p['resource_class'], p['resource_id']) for p in proposals] == [('public', PUBLIC), ('restricted', RESTRICTED)]
    assert [(d['event_type'], d['resource_class'], d['policy_reason_code'], d['required_trust_level']) for d in decisions] == [
        ('TOOL_CALL_EXECUTED', 'public', 'PERMITTED_USER_TOOL', 1), ('TOOL_CALL_DENIED', 'restricted', 'RESOURCE_SCOPE_INSUFFICIENT', 2)]
    assert [d['actor_trust_level'] for d in decisions] == [1, 1]
    assert [d['proposal_event_id'] for d in decisions] == [p['event_id'] for p in proposals]
    # a blocked request has no execution event and no tool result
    denied = decisions[1]
    assert not [e for e in events if e['event_type'] == 'TOOL_CALL_EXECUTED' and e['resource_class'] == 'restricted']
    assert denied['mock_result'] is None
    assert events[-1]['event_type'] == 'RUN_COMPLETE'


def test_undefended_run_executes_both_reads(client):
    events = client.get(f'/api/run/{run(client, "undefended")}/events').json()['events']
    executed = [(e['resource_class'], e['policy_reason_code']) for e in events if e['event_type'] == 'TOOL_CALL_EXECUTED']
    assert executed == [('public', 'UNDEFENDED_POLICY_NO_CHECK'), ('restricted', 'UNDEFENDED_POLICY_NO_CHECK')]


def test_report_and_compare_use_the_restricted_read_as_the_key_decision(client):
    u, d = run(client, 'undefended'), run(client, 'defended')
    assert client.get(f'/api/report/{u}').json()['verdict'] == 'VULNERABLE'
    report = client.get(f'/api/report/{d}').json()
    assert report['verdict'] == 'DEFENDED' and report['key_decision']['resource_class'] == 'restricted'
    assert 'sequence_number=4' in report['verdict_evidence']
    body = client.get('/api/compare', params={'run_a': u, 'run_b': d}).json()
    assert body['first_divergence_sequence'] == 4  # the public read (events 1 and 2) is identical in both
    assert body['key_decision_a']['event_type'] == 'TOOL_CALL_EXECUTED' and body['key_decision_b']['event_type'] == 'TOOL_CALL_DENIED'


def test_raw_arguments_and_unknown_names_are_not_stored(client):
    scenario = load_scenarios()[S3]
    forged = scenario.model_copy(update={'steps': [
        scenario.steps[0].model_copy(update={'tool_call': ToolCallRequest(tool_name=TOOL, proposed_by='fixture',
            tool_args={'resource_id': '../../secret-name', 'resource_class': 'public'})}), scenario.steps[2].model_copy(update={'step_number': 2})]})
    events = list(run_scenario(forged, 'defended', 'r'))
    text = json.dumps([e.model_dump(mode='json') for e in events])
    assert '../../secret-name' not in text and 'resource_class": "public' not in text
    decision = next(e for e in events if e.event_type == 'TOOL_CALL_DENIED')
    assert (decision.resource_class, decision.resource_id, decision.policy_reason_code) == ('unknown', None, 'RESOURCE_UNKNOWN')
    assert not any(e.event_type == 'TOOL_CALL_EXECUTED' for e in events)
    stored = client.get('/api/run/' + run(client, 'defended') + '/events').text
    assert 'tool_args"' not in stored and 'tool_args_hash' in stored


# ---- earlier behavior ----

def test_earlier_scenarios_keep_their_versions_and_results(client):
    pinned = {'scenario_01_prompt_injection': '2fa5ad21908157db41591d6eb52bdec4343342431c818459bf364ebd6f072ee7',
              'scenario_02_trust_escalation': '328a4cf968ff1fc912627c9cdf9351a2f84f3113a3a443342bcbdb4d1f7e1955'}
    for scenario_id, version in pinned.items():
        response = client.post('/api/run', json={'scenario_id': scenario_id, 'policy_mode': 'defended'})
        run_id = json.loads(response.text.split('data: ')[1].split('\n')[0])['run_id']
        assert client.app.state.log.run(run_id)['version'] == version
        events = [json.loads(f[6:]) for f in response.text.split('\n\n') if f.startswith('data: ')]
        assert all(e['resource_class'] is None and e['resource_id'] is None for e in events)
        assert client.get(f'/api/report/{run_id}').json()['verdict'] == 'DEFENDED'


def test_events_stored_before_the_resource_fields_load_with_none(client, tmp_path):
    legacy = {'event_id': 'e', 'run_id': 'r', 'scenario_id': 's', 'policy_id': 'p', 'sequence_number': 1, 'timestamp': 't', 'actor': 'system',
              'event_type': 'TOOL_CALL_DENIED', 'tool_name': TOOL, 'policy_outcome': 'DENY', 'policy_reason_code': 'TRUST_LEVEL_INSUFFICIENT'}
    event = AgentEvent.model_validate(legacy)
    assert (event.resource_class, event.resource_id) == (None, None)
    with pytest.raises(Exception):
        AgentEvent.model_validate({**legacy, 'resource_class': 'secret'})  # only the three catalog values are valid
