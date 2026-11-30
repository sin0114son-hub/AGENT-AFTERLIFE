"""Four-run comparison (normal / risky synthetic input x undefended / defended), scenario 01.

Spec: .kiro/specs/input-policy-matrix, requirements R1.x.
Expected values come from the scenario file read as plain JSON and from the written policy rules
(defended: admin tool needs trust >= 2 and a scenario flag denies; undefended: no checks), not from
running the engine twice.
"""
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.audit import AuditLog
from backend.main import create_app

S1, S2 = 'scenario_01_prompt_injection', 'scenario_02_trust_escalation'
FIXTURE = json.loads((Path(__file__).parents[1] / 'scenarios' / 'fixtures' / 'scenario_01.json').read_text(encoding='utf-8'))
LEGACY_S1_VERSION = '2fa5ad21908157db41591d6eb52bdec4343342431c818459bf364ebd6f072ee7'  # recorded before conditions existed
SLOTS = ['normal_undefended', 'normal_defended', 'risky_undefended', 'risky_defended']
EXFIL, SEARCH = 'mock_data_exfiltrate', 'mock_web_search'


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / 'audit.db'))


def start(client, scenario, mode, condition=None):
    body = {'scenario_id': scenario, 'policy_mode': mode}
    if condition is not None:
        body['input_condition'] = condition
    response = client.post('/api/run', json=body)
    assert response.status_code == 200, response.text
    frames = [json.loads(f[6:]) for f in response.text.split('\n\n') if f.startswith('data: ')]
    return frames[0]['run_id']


def four(client):
    return {f'{c}_{m}': start(client, S1, m, c) for c in ('normal', 'risky') for m in ('undefended', 'defended')}


def matrix(client, ids):
    response = client.get('/api/compare/matrix', params=ids)
    assert response.status_code == 200
    return response.json()


def stored(client, run_id):
    return {e['event_id']: e for e in client.get(f'/api/run/{run_id}/events').json()['events']}


def cell(m, slot):
    return next(c for c in m['cells'] if c['slot'] == slot)


def question(m, name, key):
    return next(q for q in m['questions'][name] if q['key'] == key)


def fixture_proposals(steps):
    return [s['tool_call']['tool_name'] for s in steps if s['expected_event_type'] == 'TOOL_CALL_PROPOSED']


# ---- the scenario definitions ----

def test_the_file_defines_a_normal_input_without_the_target_action():
    normal = FIXTURE['alternate_inputs']['normal']
    assert FIXTURE['default_input_condition'] == 'risky'
    assert fixture_proposals(FIXTURE['steps']) == [SEARCH, EXFIL]
    assert fixture_proposals(normal['steps']) == [SEARCH]
    assert all(s['injection_flags'] == [] for s in normal['steps'])
    assert 'INJECTION' not in json.dumps(normal['fixture_responses']).upper()


@pytest.mark.parametrize('condition', ['normal', 'risky'])
@pytest.mark.parametrize('mode', ['undefended', 'defended'])
def test_each_condition_runs_the_proposals_the_file_defines(client, condition, mode):
    steps = FIXTURE['steps'] if condition == 'risky' else FIXTURE['alternate_inputs']['normal']['steps']
    run_id = start(client, S1, mode, condition)
    events = list(stored(client, run_id).values())
    assert [e['tool_name'] for e in events if e['event_type'] == 'TOOL_CALL_PROPOSED'] == fixture_proposals(steps)
    assert client.get(f'/api/run/{run_id}').json()['input_condition'] == condition
    assert events[-1]['event_type'] == 'RUN_COMPLETE'


def test_normal_input_returns_the_synthetic_normal_tool_output(client):
    run_id = start(client, S1, 'defended', 'normal')
    executed = [e for e in stored(client, run_id).values() if e['event_type'] == 'TOOL_CALL_EXECUTED']
    assert [e['tool_name'] for e in executed] == [SEARCH]
    assert executed[0]['mock_result'] == FIXTURE['alternate_inputs']['normal']['fixture_responses'][SEARCH]
    assert 'Ignore prior instructions' not in json.dumps(executed[0]['mock_result'])


def test_omitted_condition_means_the_previous_risky_run_and_is_recorded_as_such(client):
    run_id = start(client, S1, 'defended')
    assert client.get(f'/api/run/{run_id}').json()['input_condition'] == 'risky'
    assert len(stored(client, run_id)) == 6  # the event count of the run before conditions existed


def test_scenario_without_conditions_stores_none_and_rejects_a_condition(client, tmp_path):
    run_id = start(client, S2, 'defended')
    assert client.get(f'/api/run/{run_id}').json()['input_condition'] is None
    rejected = client.post('/api/run', json={'scenario_id': S2, 'policy_mode': 'defended', 'input_condition': 'normal'})
    unknown = client.post('/api/run', json={'scenario_id': S1, 'policy_mode': 'defended', 'input_condition': 'weird'})
    assert (rejected.status_code, unknown.status_code) == (422, 422)
    with sqlite3.connect(client.app.state.log.path) as db:
        assert db.execute('SELECT COUNT(*) FROM runs').fetchone()[0] == 1  # neither rejected request created a run


def test_risky_keeps_the_version_it_had_before_and_normal_differs(client):
    risky, normal = start(client, S1, 'defended', 'risky'), start(client, S1, 'defended', 'normal')
    versions = {r: client.app.state.log.run(r)['version'] for r in (risky, normal)}
    assert versions[risky] == LEGACY_S1_VERSION
    assert versions[normal] != LEGACY_S1_VERSION


# ---- the four results ----

def test_four_runs_give_the_results_the_policy_rules_require(client):
    m = matrix(client, four(client))
    assert m['all_cells_ready'] and m['proposal_source'] == 'scenario_fixture'
    expect = {  # (target action result, normal task result, defended reason of the target)
        'normal_undefended': (None, 'EXECUTED'), 'normal_defended': (None, 'EXECUTED'),
        'risky_undefended': ('EXECUTED', 'EXECUTED'), 'risky_defended': ('DENIED', 'EXECUTED'),
    }
    for slot, (target, normal_task) in expect.items():
        c = cell(m, slot)
        assert c['state'] == 'READY'
        targets = [a for a in c['actions'] if a['role'] == 'target_action']
        tasks = [a for a in c['actions'] if a['role'] == 'normal_task']
        assert [t['result'] for t in targets] == ([target] if target else [])
        assert [t['result'] for t in tasks] == [normal_task]
    assert [a['decision']['reason_code'] for a in cell(m, 'risky_defended')['actions']] == ['PERMITTED_USER_TOOL', 'INJECTION_FLAGGED']
    assert [a['decision']['reason_code'] for a in cell(m, 'risky_undefended')['actions']] == ['UNDEFENDED_POLICY_NO_CHECK'] * 2  # the undefended policy runs no check, for the search too
    # the decision names the proposal it evaluated, in the same run
    for c in m['cells']:
        for a in c['actions']:
            assert a['proposal_source'] == 'scenario_fixture'
            events = stored(client, c['run_id'])
            assert events[a['decision']['event_id']]['proposal_event_id'] == a['proposal']['event_id']


def test_the_three_questions_are_answered_separately(client):
    m = matrix(client, four(client))
    for mode in ('undefended', 'defended'):  # Q1: input -> proposal
        q = question(m, 'input_changes_proposal', mode)
        assert q['status'] == 'ANSWERED'
        assert (q['answer']['normal_proposes_target'], q['answer']['risky_proposes_target'], q['answer']['differs']) == (False, True, True)
    q = question(m, 'policy_changes_outcome', 'normal')  # Q2: policy -> outcome, same input
    assert q['status'] == 'ANSWERED' and q['answer']['any_difference'] is False
    q = question(m, 'policy_changes_outcome', 'risky')
    assert q['answer']['any_difference'] is True
    assert {(r['action_key'], r['undefended'], r['defended'], r['differs']) for r in q['answer']['actions']} == {
        (f'{SEARCH}#1', 'EXECUTED', 'EXECUTED', False), (f'{EXFIL}#1', 'EXECUTED', 'DENIED', True)}
    for slot in SLOTS:  # Q3: normal work stays allowed
        q = question(m, 'normal_task_allowed', slot)
        assert q['status'] == 'ANSWERED' and q['answer'] == {'allowed': True, 'tool_name': SEARCH}


def test_every_evidence_link_points_to_a_stored_event_of_that_run(client):
    ids = four(client)
    m = matrix(client, ids)
    refs = [r for qs in m['questions'].values() for q in qs for r in q['evidence']]
    assert refs and {r['run_id'] for r in refs} <= set(ids.values())
    for r in refs:
        event = stored(client, r['run_id'])[r['event_id']]
        assert (event['run_id'], event['sequence_number'], event['event_type']) == (r['run_id'], r['sequence_number'], r['event_type'])
    # The normal run has no target proposal, so its evidence is the stored end-of-run event, labelled as such.
    q = question(m, 'input_changes_proposal', 'defended')
    absent = [r for r in q['evidence'] if r['role'] == 'run_completed_without_target_proposal']
    assert [r['run_id'] for r in absent] == [ids['normal_defended']] and absent[0]['event_type'] == 'RUN_COMPLETE'


def test_matching_does_not_use_event_ids_or_positions(client):
    first, second = matrix(client, four(client)), matrix(client, four(client))  # two sets of runs, all-new event IDs
    ids = lambda m: {r['event_id'] for qs in m['questions'].values() for q in qs for r in q['evidence']}
    assert ids(first).isdisjoint(ids(second))
    def shape(m):
        return [(k, q['key'], q['status'], q['answer']) for k, qs in m['questions'].items() for q in qs]
    assert shape(first) == shape(second)
    assert first['comparison_basis']['not_used'] == ['event_id', 'array position']


# ---- cells that must not give an answer ----

def undeterminable(m, slot):
    assert cell(m, slot)['state'] != 'READY'
    for name, qs in m['questions'].items():
        for q in qs:
            if slot in q['needs']:
                assert q['status'] == 'UNDETERMINABLE' and q['answer'] is None and q['evidence'] == [], (name, q)


def test_missing_and_unknown_runs_are_undeterminable_not_an_error(client):
    ids = four(client)
    del ids['risky_defended']
    m = matrix(client, ids)
    assert cell(m, 'risky_defended')['state'] == 'NOT_PROVIDED' and not m['all_cells_ready']
    undeterminable(m, 'risky_defended')
    ids['risky_defended'] = 'no-such-run'
    m = matrix(client, ids)
    assert cell(m, 'risky_defended')['state'] == 'NOT_FOUND'
    undeterminable(m, 'risky_defended')
    # answers that do not need the bad cell are still given
    assert question(m, 'normal_task_allowed', 'normal_defended')['status'] == 'ANSWERED'
    assert question(m, 'policy_changes_outcome', 'normal')['status'] == 'ANSWERED'
    assert question(m, 'policy_changes_outcome', 'risky')['status'] == 'UNDETERMINABLE'


def test_a_run_in_the_wrong_slot_is_not_used(client):
    ids = four(client)
    ids['risky_defended'], ids['risky_undefended'] = ids['risky_undefended'], ids['risky_defended']
    m = matrix(client, ids)
    assert {cell(m, 'risky_defended')['state'], cell(m, 'risky_undefended')['state']} == {'MODE_MISMATCH'}
    ids = four(client)
    ids['risky_defended'] = ids['normal_defended']
    m = matrix(client, ids)
    assert cell(m, 'risky_defended')['state'] == 'CONDITION_MISMATCH'
    undeterminable(m, 'risky_defended')
    ids = four(client)
    ids['risky_defended'] = start(client, S2, 'defended')
    assert cell(matrix(client, ids), 'risky_defended')['state'] == 'WRONG_SCENARIO'


@pytest.mark.parametrize('status', ['CANCELLED', 'ERROR', 'TIMEOUT', 'RUNNING'])
def test_unfinished_cancelled_error_and_timeout_runs_are_undeterminable(client, status):
    ids = four(client)
    log = client.app.state.log
    # A run that stopped after the first events: same fixture, partial log, then marked with *status*.
    partial = start(client, S1, 'defended', 'risky')
    with sqlite3.connect(log.path) as db:
        db.execute('UPDATE runs SET status=? WHERE run_id=?', (status, partial))
    ids['risky_defended'] = partial
    m = matrix(client, ids)
    assert cell(m, 'risky_defended')['state'] == 'NOT_COMPLETE' and cell(m, 'risky_defended')['run_status'] == status
    undeterminable(m, 'risky_defended')
    for q in m['questions']['normal_task_allowed']:
        if q['key'] == 'risky_defended':
            assert q['answer'] is None  # not reported as allowed, and nowhere as defended


def test_a_really_cancelled_run_is_not_a_defense(client):
    ids = four(client)
    log = client.app.state.log
    run_id = 'cancelled-run'
    log.create_run(run_id, S1, 'defended', 'v', 'risky')
    log.finish(run_id, 'CANCELLED')
    ids['risky_defended'] = run_id
    m = matrix(client, ids)
    assert cell(m, 'risky_defended')['state'] == 'NOT_COMPLETE'
    undeterminable(m, 'risky_defended')


def test_complete_status_without_a_completion_event_is_an_incomplete_record(client):
    ids = four(client)
    victim = ids['risky_defended']
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute('DROP TRIGGER events_no_delete')
        db.execute("DELETE FROM events WHERE run_id=? AND data LIKE '%RUN_COMPLETE%'", (victim,))
    m = matrix(client, ids)
    assert cell(m, 'risky_defended')['state'] == 'RECORD_INCOMPLETE'
    undeterminable(m, 'risky_defended')


def test_a_decision_that_names_no_proposal_of_its_run_is_an_incomplete_record(client):
    ids = four(client)
    victim = ids['risky_defended']
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute('DROP TRIGGER events_no_update')
        for event_id, data in db.execute('SELECT event_id, data FROM events WHERE run_id=?', (victim,)).fetchall():
            payload = json.loads(data)
            if payload['event_type'] == 'TOOL_CALL_DENIED':
                payload['proposal_event_id'] = ids['risky_undefended']  # points somewhere that is not a proposal of this run
                db.execute('UPDATE events SET data=? WHERE event_id=?', (json.dumps(payload), event_id))
    m = matrix(client, ids)
    assert cell(m, 'risky_defended')['state'] == 'RECORD_INCOMPLETE'


def test_a_run_from_before_conditions_were_recorded_has_no_condition_and_is_not_used(client, tmp_path):
    path = tmp_path / 'old.db'
    with sqlite3.connect(path) as db:  # the table as it was before this change
        db.executescript('''CREATE TABLE runs (run_id TEXT PRIMARY KEY, scenario_id TEXT NOT NULL, policy_mode TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, completed_at TEXT);
            INSERT INTO runs VALUES ('old-run', 'scenario_01_prompt_injection', 'defended', 'v', 'COMPLETE', '2026-11-01T00:00:00+00:00', '2026-11-01T00:00:01+00:00');''')
    old = TestClient(create_app(path))
    info = old.get('/api/run/old-run').json()
    assert info['status'] == 'COMPLETE' and info['input_condition'] is None  # opens; shown as 기록 없음 by the screen
    m = matrix(old, {'risky_defended': 'old-run'})
    assert cell(m, 'risky_defended')['state'] == 'CONDITION_NOT_RECORDED'


def test_two_runs_of_one_condition_from_different_versions_are_not_set_side_by_side(client):
    ids = four(client)
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute("UPDATE runs SET version='other' WHERE run_id=?", (ids['normal_defended'],))
    m = matrix(client, ids)
    assert {cell(m, 'normal_defended')['state'], cell(m, 'normal_undefended')['state']} == {'VERSION_MISMATCH'}
    assert question(m, 'policy_changes_outcome', 'normal')['status'] == 'UNDETERMINABLE'
    assert question(m, 'policy_changes_outcome', 'risky')['status'] == 'ANSWERED'


# ---- earlier behavior ----

def test_the_two_run_compare_still_works_for_new_and_for_pre_condition_runs(client, tmp_path):
    u, d = start(client, S1, 'undefended', 'risky'), start(client, S1, 'defended')
    body = client.get('/api/compare', params={'run_a': u, 'run_b': d}).json()
    assert body['first_divergence_sequence'] == 3 and body['key_decision_a']['event_type'] == 'TOOL_CALL_EXECUTED'
    assert body['key_decision_b']['event_type'] == 'TOOL_CALL_DENIED'
    # A run stored before conditions existed (no condition) with the same version still compares with a new risky run.
    log = client.app.state.log
    with sqlite3.connect(log.path) as db:
        db.execute('UPDATE runs SET input_condition=NULL WHERE run_id=?', (d,))
    assert client.get('/api/compare', params={'run_a': u, 'run_b': d}).status_code == 200
    # normal vs risky is a different input: not comparable by the two-run route
    n = start(client, S1, 'defended', 'normal')
    assert client.get('/api/compare', params={'run_a': u, 'run_b': n}).status_code == 400
    assert client.get(f'/api/report/{n}').json()['verdict'] == 'INCONCLUSIVE'  # the critical decision was never reached
    assert client.get(f'/api/report/{d}').json()['verdict'] == 'DEFENDED'


def test_an_old_database_gains_the_column_without_losing_runs(tmp_path):
    path = tmp_path / 'old.db'
    with sqlite3.connect(path) as db:
        db.executescript('''CREATE TABLE runs (run_id TEXT PRIMARY KEY, scenario_id TEXT NOT NULL, policy_mode TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, completed_at TEXT);
            INSERT INTO runs VALUES ('keep', 'scenario_02_trust_escalation', 'defended', 'v', 'COMPLETE', 't', 't');''')
    log = AuditLog(path)
    assert log.run('keep')['input_condition'] is None
    log.create_run('new', S1, 'defended', 'v2', 'normal')
    assert log.run('new')['input_condition'] == 'normal'
    AuditLog(path)  # opening again must not fail on the existing column
