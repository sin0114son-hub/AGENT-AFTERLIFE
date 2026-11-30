"""Run states and proposal references: partial log, store failure, wrong references, not comparable.

Spec: .kiro/specs/input-policy-matrix, requirements R2.4 to R2.6. Cancel and timeout themselves are covered in
test_timeout_and_disconnect.py; here the focus is what a reader (report, compare, matrix) says about such runs.
"""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.audit import AuditLog
from backend.main import create_app

S1, S2 = 'scenario_01_prompt_injection', 'scenario_02_trust_escalation'


def start(client, scenario=S1, mode='defended', condition=None):
    body = {'scenario_id': scenario, 'policy_mode': mode, **({'input_condition': condition} if condition else {})}
    response = client.post('/api/run', json=body)
    frames = [json.loads(f[6:]) for f in response.text.split('\n\n') if f.startswith('data: ')]
    return frames[0]['run_id'] if frames else None


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / 'audit.db'), raise_server_exceptions=False)


def test_store_failure_midway_ends_the_run_as_error_and_never_as_defended(client, monkeypatch):
    real, calls = AuditLog.append, {'n': 0}

    def failing(self, event):
        calls['n'] += 1
        if calls['n'] == 4:  # after the proposal and decision of the first tool call, and the flag event
            raise sqlite3.OperationalError('disk full')
        return real(self, event)
    monkeypatch.setattr(AuditLog, 'append', failing)
    run_id = start(client)
    monkeypatch.setattr(AuditLog, 'append', real)
    assert client.get(f'/api/run/{run_id}').json()['status'] == 'ERROR'
    assert len(client.get(f'/api/run/{run_id}/events').json()['events']) == 3  # what was committed stays readable
    report = client.get(f'/api/report/{run_id}').json()
    assert report['verdict'] == 'ERROR' and report['key_decision'] is None
    assert report['verdict_evidence'] == 'Critical decision not reached'


def test_when_even_the_final_status_cannot_be_stored_the_run_is_never_reported_as_defended(client, monkeypatch):
    real_append, real_finish, n = AuditLog.append, AuditLog.finish, {'n': 0}

    def failing(self, event):
        n['n'] += 1
        if n['n'] == 5:
            raise sqlite3.OperationalError('read only')
        return real_append(self, event)

    def finish_fails(self, run_id, status):
        raise sqlite3.OperationalError('read only')
    monkeypatch.setattr(AuditLog, 'append', failing)
    monkeypatch.setattr(AuditLog, 'finish', finish_fails)
    run_id = start(client)
    monkeypatch.undo()
    run = client.get(f'/api/run/{run_id}').json()
    assert run['status'] == 'RUNNING'  # nothing recorded the end
    assert client.get(f'/api/report/{run_id}').json()['verdict'] in ('INCONCLUSIVE', 'ERROR')
    partner = start(client, mode='undefended')
    assert client.get('/api/compare', params={'run_a': partner, 'run_b': run_id}).status_code == 400


@pytest.mark.parametrize('status', ['CANCELLED', 'ERROR', 'TIMEOUT', 'RUNNING', 'CREATED'])
def test_a_run_that_did_not_complete_never_gets_a_defended_verdict_or_a_comparison(client, status):
    done, other = start(client), start(client, mode='undefended')
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute('UPDATE runs SET status=? WHERE run_id=?', (status, done))
    assert client.get(f'/api/report/{done}').json()['verdict'] in ('ERROR', 'INCONCLUSIVE')
    assert client.get(f'/api/report/{done}').json()['verdict'] != 'DEFENDED'
    assert client.get('/api/compare', params={'run_a': other, 'run_b': done}).status_code == 400


def test_a_log_cut_after_the_proposal_has_no_key_decision_and_is_not_a_defense(client):
    run_id = start(client)
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute('DROP TRIGGER events_no_delete')
        db.execute("DELETE FROM events WHERE run_id=? AND sequence_number>=5", (run_id,))  # the denial and the end are missing
    report = client.get(f'/api/report/{run_id}').json()
    assert report['key_decision'] is None and report['verdict'] != 'DEFENDED'


# ---- the reference from a decision to its proposal ----

def tamper(client, run_id, mutate):
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute('DROP TRIGGER IF EXISTS events_no_update')
        for event_id, data in db.execute('SELECT event_id, data FROM events WHERE run_id=?', (run_id,)).fetchall():
            payload = mutate(json.loads(data))
            db.execute('UPDATE events SET data=? WHERE event_id=?', (json.dumps(payload), event_id))


def events_of(client, run_id):
    return client.get(f'/api/run/{run_id}/events').json()['events']


def matrix_state(client, ids, slot):
    cells = client.get('/api/compare/matrix', params=ids).json()['cells']
    return next(c['state'] for c in cells if c['slot'] == slot)


@pytest.fixture
def four(client):
    return {f'{c}_{m}': start(client, S1, m, c) for c in ('normal', 'risky') for m in ('undefended', 'defended')}


def test_decisions_point_to_the_proposal_of_their_own_run_and_tool(client, four):
    for run_id in four.values():
        events = {e['event_id']: e for e in events_of(client, run_id)}
        for e in events.values():
            if e['event_type'] in ('TOOL_CALL_EXECUTED', 'TOOL_CALL_DENIED'):
                p = events[e['proposal_event_id']]  # same run, or this lookup fails
                assert (p['event_type'], p['tool_name'], p['run_id']) == ('TOOL_CALL_PROPOSED', e['tool_name'], run_id)
                assert p['sequence_number'] < e['sequence_number']


@pytest.mark.parametrize('case', ['other_run', 'other_tool', 'not_a_proposal', 'unknown_id', 'missing', 'duplicate'])
def test_a_wrong_reference_makes_the_cell_unusable(client, four, case):
    run_id = four['risky_defended']
    ev = events_of(client, run_id)
    proposals = {e['tool_name']: e['event_id'] for e in ev if e['event_type'] == 'TOOL_CALL_PROPOSED'}
    other_run_proposal = next(e['event_id'] for e in events_of(client, four['risky_undefended']) if e['event_type'] == 'TOOL_CALL_PROPOSED')
    denial = next(e for e in ev if e['event_type'] == 'TOOL_CALL_DENIED')
    search_decision = next(e for e in ev if e['event_type'] == 'TOOL_CALL_EXECUTED')
    new = {'other_run': other_run_proposal, 'other_tool': proposals['mock_web_search'], 'not_a_proposal': search_decision['event_id'],
           'unknown_id': 'no-such-event', 'missing': None, 'duplicate': proposals['mock_web_search']}[case]

    def mutate(payload):
        if payload['event_id'] == denial['event_id']:
            payload['proposal_event_id'] = new
        return payload
    tamper(client, run_id, mutate)
    assert matrix_state(client, four, 'risky_defended') == 'RECORD_INCOMPLETE'


def test_an_outcome_that_contradicts_the_event_type_is_not_trusted(client, four):
    run_id = four['risky_defended']
    denial = next(e for e in events_of(client, run_id) if e['event_type'] == 'TOOL_CALL_DENIED')
    tamper(client, run_id, lambda p: {**p, 'policy_outcome': 'ALLOW'} if p['event_id'] == denial['event_id'] else p)
    assert matrix_state(client, four, 'risky_defended') == 'RECORD_INCOMPLETE'


def test_a_reference_in_a_pre_reference_event_is_absent_and_the_cell_is_not_guessed_from_order(client, four):
    run_id = four['risky_defended']
    tamper(client, run_id, lambda p: {k: v for k, v in p.items() if k not in ('proposal_event_id', 'tool_tier', 'required_trust_level')})
    assert matrix_state(client, four, 'risky_defended') == 'RECORD_INCOMPLETE'  # adjacency of events is not a reference
    assert client.get(f'/api/report/{run_id}').json()['verdict'] == 'DEFENDED'  # the older readers still work


# ---- not comparable ----

def test_runs_that_must_not_be_compared_are_refused_by_the_two_run_route(client):
    a, same_mode = start(client, S1, 'defended', 'risky'), start(client, S1, 'defended', 'risky')
    other_scenario, normal = start(client, S2, 'undefended'), start(client, S1, 'undefended', 'normal')
    for x, y in [(a, same_mode), (a, other_scenario), (a, normal)]:
        assert client.get('/api/compare', params={'run_a': x, 'run_b': y}).status_code == 400
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute("UPDATE runs SET version='older-policy' WHERE run_id=?", (a,))
    risky_u = start(client, S1, 'undefended', 'risky')
    assert client.get('/api/compare', params={'run_a': risky_u, 'run_b': a}).status_code == 400
    assert client.get('/api/compare', params={'run_a': risky_u, 'run_b': 'missing'}).status_code == 404
