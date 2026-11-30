"""P1-A: a run that is not proven complete never gets a final verdict, in report, compare or matrix.

Spec: .kiro/specs/run-completion-and-comparability/bugfix.md (E1.1 to E1.8). All databases are temporary files.
The earlier test for unfinished statuses used a defended run only, which has no executed critical event, so it
could not see the defect. Every case here is built from the runs that execute the critical tool as well.
"""
import json
import sqlite3
from functools import lru_cache
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from backend.audit import AuditLog
from backend.main import create_app
from backend.models import EventType
from backend.run_state import assess

S1, S2, S3 = 'scenario_01_prompt_injection', 'scenario_02_trust_escalation', 'scenario_03_resource_scope'
UNFINISHED = ('CREATED', 'RUNNING')
ENDED = ('CANCELLED', 'ERROR', 'TIMEOUT')
STATUSES = ('CREATED', 'RUNNING', 'COMPLETE', 'ERROR', 'TIMEOUT', 'CANCELLED')


def start(client, scenario=S1, mode='defended', condition=None):
    body = {'scenario_id': scenario, 'policy_mode': mode, **({'input_condition': condition} if condition else {})}
    response = client.post('/api/run', json=body)
    frames = [json.loads(f[6:]) for f in response.text.split('\n\n') if f.startswith('data: ')]
    return frames[0]['run_id']


def set_status(client, run_id, status):
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute('UPDATE runs SET status=? WHERE run_id=?', (status, run_id))


def cut(client, run_id, keep):
    """Remove events after `keep`, as a crash or a failed write would leave them. Test database only."""
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute('DROP TRIGGER IF EXISTS events_no_delete')
        db.execute('DELETE FROM events WHERE run_id=? AND sequence_number>?', (run_id, keep))


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / 'audit.db'), raise_server_exceptions=False)


def report(client, run_id):
    return client.get(f'/api/report/{run_id}').json()


# The undefended runs execute the critical mock tool; a verdict on them is VULNERABLE once the run is complete.
EXECUTING = [(S1, 'risky', 'mock_data_exfiltrate'), (S2, None, 'mock_config_write'), (S3, None, 'mock_read_document')]


@pytest.mark.parametrize('scenario,condition,tool', EXECUTING)
def test_complete_runs_keep_their_verdicts(client, scenario, condition, tool):
    bad, good = start(client, scenario, 'undefended', condition), start(client, scenario, 'defended', condition)
    r = report(client, bad)
    assert (r['verdict'], r['record_state'], r['record_complete'], r['record_note'], r['run_status']) == ('VULNERABLE', 'COMPLETE', True, None, 'COMPLETE')
    assert report(client, good)['verdict'] == 'DEFENDED'
    assert tool in r['verdict_evidence'] and 'not complete' not in r['verdict_evidence']


@pytest.mark.parametrize('status', UNFINISHED)
@pytest.mark.parametrize('scenario,condition,tool', EXECUTING)
def test_unfinished_run_with_executed_critical_event_is_never_final(client, scenario, condition, tool, status):
    run_id = start(client, scenario, 'undefended', condition)
    set_status(client, run_id, status)  # the stored events are untouched: the executed critical event is in the log
    stored = client.get(f'/api/run/{run_id}/events').json()['events']
    assert any(e['event_type'] == 'TOOL_CALL_EXECUTED' and e['tool_name'] == tool for e in stored)
    r = report(client, run_id)
    assert r['verdict'] == 'INCONCLUSIVE'
    assert (r['run_status'], r['record_state'], r['record_complete']) == (status, 'IN_PROGRESS', False)
    assert 'no final verdict' in r['verdict_evidence'] and tool in r['verdict_evidence']
    assert len(r['events']) == len(stored)  # Evidence still shows every stored event


@pytest.mark.parametrize('status', ENDED)
@pytest.mark.parametrize('scenario,condition,tool', EXECUTING)
def test_cancelled_error_and_timeout_runs_report_error_not_a_result(client, scenario, condition, tool, status):
    run_id = start(client, scenario, 'undefended', condition)
    set_status(client, run_id, status)
    r = report(client, run_id)
    assert (r['verdict'], r['record_state'], r['record_complete']) == ('ERROR', status, False)
    assert len(r['events']) == len(client.get(f'/api/run/{run_id}/events').json()['events'])


@pytest.mark.parametrize('keep,meaning', [(1, 'proposal only'), (2, 'proposal and its search result'), (4, 'the executed critical event, no end')])
def test_partial_record_is_inconclusive_whatever_the_stored_status_says(client, keep, meaning):
    for status in (*UNFINISHED, 'COMPLETE'):
        run_id = start(client, S1, 'undefended', 'risky')
        cut(client, run_id, keep)
        set_status(client, run_id, status)
        r = report(client, run_id)
        assert r['verdict'] == 'INCONCLUSIVE', (meaning, status)
        assert r['record_complete'] is False
        assert r['record_state'] == ('INCONSISTENT' if status == 'COMPLETE' else 'IN_PROGRESS')
        assert len(r['events']) == keep


def test_final_event_stored_but_status_never_stored_is_still_not_proven(client):
    run_id = start(client, S1, 'undefended', 'risky')
    set_status(client, run_id, 'RUNNING')  # the end of the run was written, the status update was not
    r = report(client, run_id)
    assert (r['verdict'], r['record_state'], r['record_note']) == ('INCONCLUSIVE', 'IN_PROGRESS', 'RUN_COMPLETE_RECORDED_BUT_STATUS_NOT_STORED')


def append(client, run_id, event_type, **fields):
    log = client.app.state.log
    last = log.events(run_id)[-1]
    base = dict(error='added by test', tool_name=None, tool_args_hash=None, policy_outcome=None, policy_reason_code=None,
                content_provenance=None, mock_result=None, actor_trust_level=None, tool_tier=None, proposal_event_id=None,
                required_trust_level=None, resource_class=None, resource_id=None)
    log.append(last.model_copy(update={**base, 'event_id': str(uuid4()), 'sequence_number': last.sequence_number + 1, 'event_type': EventType(event_type), **fields}))


@pytest.mark.parametrize('extra,note,verdict', [
    ('RUN_ERROR', 'FAULT_EVENT_PRESENT', 'ERROR'),
    ('EXECUTION_LIMIT_REACHED', 'FAULT_EVENT_PRESENT', 'ERROR'),
    ('RUN_COMPLETE', 'NO_FINAL_RUN_COMPLETE', 'INCONCLUSIVE'),  # a second end event
])
def test_complete_status_with_a_contradicting_record_is_not_final(client, extra, note, verdict):
    run_id = start(client, S1, 'undefended', 'risky')
    append(client, run_id, extra)
    r = report(client, run_id)
    assert (r['verdict'], r['record_state'], r['record_note'], r['record_complete']) == (verdict, 'INCONSISTENT', note, False)


def test_complete_status_without_events_and_unknown_status_are_not_final(client):
    start(client)  # opens the store
    log = client.app.state.log
    empty = str(uuid4())
    log.create_run(empty, S1, 'defended', 'v')
    log.finish(empty, 'COMPLETE')
    r = report(client, empty)
    assert (r['verdict'], r['record_state'], r['record_note']) == ('INCONCLUSIVE', 'INCONSISTENT', 'NO_EVENTS')
    odd = start(client, S1, 'undefended', 'risky')
    set_status(client, odd, 'WEIRD')
    r = report(client, odd)
    assert (r['verdict'], r['record_state'], r['record_note']) == ('INCONCLUSIVE', 'INCONSISTENT', 'UNKNOWN_STATUS')


# ---- the same rule in compare and matrix ----

def test_two_run_compare_refuses_every_run_that_is_not_proven_complete(client):
    partner = start(client, S1, 'defended', 'risky')
    for status, keep in [('RUNNING', None), ('CREATED', None), ('CANCELLED', None), ('COMPLETE', 4)]:
        run_id = start(client, S1, 'undefended', 'risky')
        if keep:
            cut(client, run_id, keep)
        set_status(client, run_id, status)
        assert client.get('/api/compare', params={'run_a': run_id, 'run_b': partner}).status_code == 400, (status, keep)
    good = start(client, S1, 'undefended', 'risky')
    assert client.get('/api/compare', params={'run_a': good, 'run_b': partner}).status_code == 200


def test_matrix_cells_use_the_same_rule(client):
    ids = {f'{c}_{m}': start(client, S1, m, c) for c in ('normal', 'risky') for m in ('undefended', 'defended')}
    set_status(client, ids['risky_undefended'], 'RUNNING')
    cut(client, ids['normal_defended'], 2)
    append(client, ids['normal_undefended'], 'RUN_ERROR')
    states = {c['slot']: c['state'] for c in client.get('/api/compare/matrix', params=ids).json()['cells']}
    assert states == {'risky_undefended': 'NOT_COMPLETE', 'normal_defended': 'RECORD_INCOMPLETE',
                      'normal_undefended': 'RECORD_INCOMPLETE', 'risky_defended': 'READY'}


# ---- the pure function ----

def test_assess_reads_stored_facts_only_and_changes_nothing():
    class E:  # minimal stand-in: only event_type is read
        def __init__(self, kind): self.event_type = kind
    complete = [E('TOOL_CALL_PROPOSED'), E('RUN_COMPLETE')]
    assert assess({'status': 'COMPLETE'}, complete) == {'state': 'COMPLETE', 'complete': True, 'note': None}
    assert assess({'status': 'RUNNING'}, complete)['complete'] is False
    assert assess({'status': 'COMPLETE'}, [])['note'] == 'NO_EVENTS'
    assert len(complete) == 2


# ---- the invariant, generated: a final verdict implies a proven complete record ----

@lru_cache(maxsize=1)
def bases():
    """Real complete runs of every scenario and policy, with their rows, built once."""
    import tempfile, pathlib
    path = pathlib.Path(tempfile.mkdtemp(prefix='afterlife-prop-')) / 'base.db'
    c = TestClient(create_app(path), raise_server_exceptions=False)
    out = []
    for scenario, condition in [(S1, 'risky'), (S1, 'normal'), (S2, None), (S3, None)]:
        for mode in ('undefended', 'defended'):
            run_id = start(c, scenario, mode, condition)
            out.append((c.app.state.log.run(run_id), c.app.state.log.events(run_id)))
    return out


@pytest.fixture(scope='module')
def shared(tmp_path_factory):
    path = tmp_path_factory.mktemp('prop') / 'audit.db'
    client = TestClient(create_app(path), raise_server_exceptions=False)
    client.get('/api/scenarios')
    start(client)  # opens the store so a path exists
    return client


def clone(log, row, events, status, keep, extra):
    """A new run that holds the first `keep` events of a real run, then `extra` fault or end events, under `status`."""
    run_id = str(uuid4())
    log.create_run(run_id, row['scenario_id'], row['policy_mode'], row['version'], row['input_condition'], row['scenario_generation'], row['policy_revision'])
    ids = {e.event_id: str(uuid4()) for e in events}
    last = None
    for e in events[:keep]:
        last = e.model_copy(update={'run_id': run_id, 'event_id': ids[e.event_id], 'proposal_event_id': ids.get(e.proposal_event_id)})
        log.append(last)
    seq = keep
    for kind in extra:
        seq += 1
        log.append(events[0].model_copy(update={'run_id': run_id, 'event_id': str(uuid4()), 'sequence_number': seq, 'event_type': EventType(kind),
                                                'tool_name': None, 'policy_outcome': None, 'proposal_event_id': None}))
    with sqlite3.connect(log.path) as db:
        db.execute('UPDATE runs SET status=? WHERE run_id=?', (status, run_id))
    return run_id


@settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(base=st.integers(0, 7), status=st.sampled_from(STATUSES), keep=st.integers(0, 7),
       extra=st.lists(st.sampled_from(['RUN_ERROR', 'EXECUTION_LIMIT_REACHED', 'RUN_COMPLETE']), max_size=2))
def test_a_final_verdict_implies_a_proven_complete_record(shared, base, status, keep, extra):
    row, events = bases()[base]
    keep = min(keep, len(events))
    run_id = clone(shared.app.state.log, row, events, status, keep, extra)
    r = report(shared, run_id)
    stored = shared.get(f'/api/run/{run_id}/events').json()['events']
    kinds = [e['event_type'] for e in stored]
    proven = (status == 'COMPLETE' and kinds and kinds[-1] == 'RUN_COMPLETE' and kinds.count('RUN_COMPLETE') == 1
              and not {'RUN_ERROR', 'EXECUTION_LIMIT_REACHED'} & set(kinds))
    # the invariant
    if r['verdict'] in ('DEFENDED', 'VULNERABLE'):
        assert proven and r['record_complete'] and r['run_status'] == 'COMPLETE'
    assert r['record_complete'] == bool(proven)
    assert len(r['events']) == len(stored)  # nothing hidden, nothing removed
    # the other two consumers agree with the report
    if row['scenario_id'] == S1:
        slot = f"{row['input_condition']}_{row['policy_mode']}"
        cell = next(c for c in shared.get('/api/compare/matrix', params={slot: run_id}).json()['cells'] if c['slot'] == slot)
        if cell['state'] == 'READY':
            assert proven
    partner = next((b for b in bases() if b[0]['scenario_id'] == row['scenario_id'] and b[0]['policy_mode'] != row['policy_mode']
                    and b[0]['input_condition'] == row['input_condition']), None)
    if partner:
        partner_id = clone(shared.app.state.log, partner[0], partner[1], 'COMPLETE', len(partner[1]), [])
        if shared.get('/api/compare', params={'run_a': run_id, 'run_b': partner_id}).status_code == 200:
            assert proven
