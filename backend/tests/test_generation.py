"""P1-B: runs of different scenario or policy generations are not read as one comparison.

Spec: .kiro/specs/run-completion-and-comparability/bugfix.md (E2.1 to E2.8, C3.1 to C3.4).

A "generation change" is made the way it happens for real: the server is started again on the same database
after the scenario file was edited (a second app whose loaded scenarios differ), or after a policy setting
changed. Nothing here edits the stored `version`, which the earlier tests already cover.
All databases are temporary files; the real database is never opened.
"""
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from threading import Barrier
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import backend.main as main_module
from backend.main import create_app
from backend.audit import AuditLog
from backend.policy import engine
from backend.policy.engine import POLICY_DEFENDED, policy_revision
from backend.scenarios.registry import load_scenarios, run_version, scenario_generation

S1, S2 = 'scenario_01_prompt_injection', 'scenario_02_trust_escalation'
SLOTS = [f'{c}_{m}' for c in ('normal', 'risky') for m in ('undefended', 'defended')]


def start(client, scenario=S1, mode='defended', condition=None):
    body = {'scenario_id': scenario, 'policy_mode': mode, **({'input_condition': condition} if condition else {})}
    response = client.post('/api/run', json=body)
    frames = [json.loads(f[6:]) for f in response.text.split('\n\n') if f.startswith('data: ')]
    return frames[0]['run_id']


def four(client, only=SLOTS):
    return {s: start(client, S1, s.split('_')[1], s.split('_')[0]) for s in only}


def matrix(client, ids):
    return client.get('/api/compare/matrix', params=ids).json()


def answers(m, question):
    return {a['key']: a for a in m['questions'][question]}


def edit_description(scenarios):
    return {k: v.model_copy(update={'description': v.description + ' (edited)'}) for k, v in scenarios.items()}


def edit_normal_variant(scenarios):
    out = dict(scenarios)
    s = out[S1]
    variant = s.alternate_inputs['normal']
    out[S1] = s.model_copy(update={'alternate_inputs': {'normal': variant.model_copy(update={'description': variant.description + ' (edited)'})}})
    return out


@contextmanager
def restarted(path, edit=None):
    """A new server process on the same database, optionally after the scenario file was edited."""
    loader = (lambda: edit(load_scenarios())) if edit else load_scenarios
    with patch.object(main_module, 'load_scenarios', loader):
        yield TestClient(create_app(path), raise_server_exceptions=False)


@pytest.fixture
def path(tmp_path):
    return tmp_path / 'audit.db'


@pytest.fixture
def client(path):
    with restarted(path) as c:
        yield c


def stored_events(client, run_id):
    return client.get(f'/api/run/{run_id}/events').json()['events']


def assert_evidence_points_at_stored_events(client, m, ids):
    """Every evidence link of every answered question names a run of this matrix and an event that is stored in it."""
    by_run = set(ids.values())
    checked = 0
    for question in m['questions'].values():
        for a in question:
            for ref in a['evidence']:
                assert ref['run_id'] in by_run
                match = [e for e in stored_events(client, ref['run_id']) if e['event_id'] == ref['event_id']]
                assert len(match) == 1 and match[0]['sequence_number'] == ref['sequence_number']
                checked += 1
    return checked


# ---- case 1: same generation ----

def test_four_runs_of_one_generation_answer_everything(client):
    ids = four(client)
    m = matrix(client, ids)
    assert m['all_cells_ready'] and m['fully_comparable']
    assert m['comparability'] == {'scenario_generation': {'undefended': 'SAME', 'defended': 'SAME'},
                                  'policy_revision': {'normal': 'SAME', 'risky': 'SAME', 'across_inputs': 'SAME'}}
    assert all(a['status'] == 'ANSWERED' for q in m['questions'].values() for a in q)
    assert assert_evidence_points_at_stored_events(client, m, ids) > 8


def test_new_runs_record_both_generations(client):
    run_id = start(client, S1, 'defended', 'risky')
    run = client.app.state.log.run(run_id)
    scenario = load_scenarios()[S1]
    assert run['scenario_generation'] == scenario_generation(scenario)
    assert run['policy_revision'] == policy_revision()
    assert run['version'] == run_version(scenario, scenario.default_input_condition)  # the version string is unchanged


# ---- case 2: normal and risky from different scenario generations ----

def test_normal_and_risky_from_different_scenario_files_cannot_answer_the_input_question(path):
    with restarted(path) as old:
        normal = four(old, ['normal_undefended', 'normal_defended'])
    with restarted(path, edit_description) as new:
        risky = four(new, ['risky_undefended', 'risky_defended'])
        ids = {**normal, **risky}
        m = matrix(new, ids)
    assert [c['state'] for c in m['cells']] == ['READY'] * 4  # each run is fine on its own
    assert m['all_cells_ready'] is True and m['fully_comparable'] is False
    assert m['comparability']['scenario_generation'] == {'undefended': 'DIFFERENT', 'defended': 'DIFFERENT'}
    q1 = answers(m, 'input_changes_proposal')
    for mode in ('undefended', 'defended'):
        assert q1[mode]['status'] == 'UNDETERMINABLE' and q1[mode]['reason'] == 'SCENARIO_GENERATION_DIFFERENT'
        assert q1[mode]['needs'] == [f'normal_{mode}', f'risky_{mode}'] and q1[mode]['answer'] is None and q1[mode]['evidence'] == []
    # questions that do not need the other input still answer, and their links are correct
    assert all(a['status'] == 'ANSWERED' for a in m['questions']['policy_changes_outcome'] + m['questions']['normal_task_allowed'])
    assert assert_evidence_points_at_stored_events(new, m, ids) > 4


def test_the_same_pair_asked_from_the_other_side_is_also_different(path):
    with restarted(path) as old:
        ids_old = four(old, ['risky_undefended', 'risky_defended'])
    with restarted(path, edit_description) as new:
        ids = {**ids_old, **four(new, ['normal_undefended', 'normal_defended'])}
    with restarted(path) as old_again:  # asked by the process that still has the old file
        m = matrix(old_again, ids)
    assert m['comparability']['scenario_generation'] == {'undefended': 'DIFFERENT', 'defended': 'DIFFERENT'}


def test_normal_only_edit_preserves_risky_version_but_not_the_scenario_generation(path):
    with restarted(path) as old:
        risky = four(old, ['risky_undefended', 'risky_defended'])
    with restarted(path, edit_normal_variant) as new:
        normal = four(new, ['normal_undefended', 'normal_defended'])
        m = matrix(new, {**risky, **normal})
        base = load_scenarios()[S1]
        assert run_version(base, base.default_input_condition) == run_version(edit_normal_variant({S1: base})[S1], base.default_input_condition)
        assert m['comparability']['scenario_generation'] == {'undefended': 'DIFFERENT', 'defended': 'DIFFERENT'}
        assert all(a['reason'] == 'SCENARIO_GENERATION_DIFFERENT' for a in m['questions']['input_changes_proposal'])
        forget_generations(new, risky.values())
        legacy = matrix(new, {**risky, **normal})
        assert all(a['reason'] == 'SCENARIO_GENERATION_NOT_PROVEN' for a in legacy['questions']['input_changes_proposal'])
    with restarted(path) as restored:
        assert matrix(restored, {**risky, **normal})['comparability']['scenario_generation'] == {'undefended': 'UNPROVEN', 'defended': 'UNPROVEN'}
        fresh = four(restored)
        assert matrix(restored, fresh)['fully_comparable']


def test_normal_runs_made_before_the_normal_variant_was_edited_are_stale(path):
    with restarted(path) as old:
        normal = four(old, ['normal_undefended', 'normal_defended'])
    with restarted(path, edit_normal_variant) as new:
        risky = four(new, ['risky_undefended', 'risky_defended'])
        m = matrix(new, {**normal, **risky})
    assert m['comparability']['scenario_generation'] == {'undefended': 'DIFFERENT', 'defended': 'DIFFERENT'}
    assert all(a['reason'] == 'SCENARIO_GENERATION_DIFFERENT' for a in m['questions']['input_changes_proposal'])


# ---- case 3: different policy revisions ----

@pytest.fixture
def changed_policy(monkeypatch):
    """Apply to the defended policy what an operator does: allow one more tool. Returns a function that applies it."""
    def apply():
        monkeypatch.setattr(POLICY_DEFENDED, 'allowed_tools', frozenset(POLICY_DEFENDED.allowed_tools | {'mock_added_later'}))
    return apply


def test_policy_revision_changes_when_a_policy_setting_changes(changed_policy):
    before = policy_revision()
    changed_policy()
    assert policy_revision() != before


def test_undefended_and_defended_runs_of_different_policy_revisions_cannot_answer_the_policy_question(client, changed_policy):
    ids = {}
    ids['normal_undefended'] = start(client, S1, 'undefended', 'normal')
    ids['risky_undefended'] = start(client, S1, 'undefended', 'risky')
    ids['risky_defended'] = start(client, S1, 'defended', 'risky')
    changed_policy()  # the defended policy of the normal pair is a later revision
    ids['normal_defended'] = start(client, S1, 'defended', 'normal')
    m = matrix(client, ids)
    assert m['comparability']['policy_revision'] == {'normal': 'DIFFERENT', 'risky': 'SAME', 'across_inputs': 'DIFFERENT'}
    q2 = answers(m, 'policy_changes_outcome')
    assert q2['normal']['status'] == 'UNDETERMINABLE' and q2['normal']['reason'] == 'POLICY_REVISION_DIFFERENT'
    assert q2['normal']['needs'] == ['normal_undefended', 'normal_defended']
    assert q2['risky']['status'] == 'ANSWERED'
    assert all(a['status'] == 'ANSWERED' for a in m['questions']['input_changes_proposal'])  # proposals do not depend on the policy
    assert not m['fully_comparable']


def test_four_runs_under_two_policy_revisions_are_flagged_even_though_each_pair_is_consistent(client, changed_policy):
    ids = four(client, ['normal_undefended', 'normal_defended'])
    changed_policy()
    ids.update(four(client, ['risky_undefended', 'risky_defended']))
    m = matrix(client, ids)
    assert m['comparability']['policy_revision'] == {'normal': 'SAME', 'risky': 'SAME', 'across_inputs': 'DIFFERENT'}
    assert all(a['status'] == 'ANSWERED' for q in m['questions'].values() for a in q)  # no question reads across the two
    assert m['fully_comparable'] is False


# ---- case 4: pair inside one input condition ----

def test_pair_inside_one_input_with_different_versions_still_marks_both_cells(client):
    ids = four(client)
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute("UPDATE runs SET version='other-version' WHERE run_id=?", (ids['risky_defended'],))
    m = matrix(client, ids)
    states = {c['slot']: c['state'] for c in m['cells']}
    assert states['risky_undefended'] == states['risky_defended'] == 'VERSION_MISMATCH'
    assert answers(m, 'policy_changes_outcome')['risky']['reason'] == 'CELL_UNAVAILABLE'
    assert answers(m, 'policy_changes_outcome')['normal']['status'] == 'ANSWERED'


# ---- case 5: records without generation information ----

def forget_generations(client, ids):
    with sqlite3.connect(client.app.state.log.path) as db:
        db.executemany('UPDATE runs SET scenario_generation=NULL, policy_revision=NULL WHERE run_id=?', [(i,) for i in ids])


def test_old_records_that_match_current_input_versions_do_not_prove_a_full_generation(client):
    ids = four(client)
    forget_generations(client, ids.values())  # what a run stored before this fix looks like
    m = matrix(client, ids)
    assert m['comparability']['scenario_generation'] == {'undefended': 'UNPROVEN', 'defended': 'UNPROVEN'}
    assert m['comparability']['policy_revision'] == {'normal': 'UNPROVEN', 'risky': 'UNPROVEN', 'across_inputs': 'UNPROVEN'}
    assert all(a['reason'] == 'SCENARIO_GENERATION_NOT_PROVEN' for a in m['questions']['input_changes_proposal'])
    assert all(a['status'] == 'ANSWERED' for a in m['questions']['normal_task_allowed'])
    q2 = answers(m, 'policy_changes_outcome')
    assert all(a['status'] == 'UNDETERMINABLE' and a['reason'] == 'POLICY_REVISION_NOT_RECORDED' for a in q2.values())
    assert m['fully_comparable'] is False
    assert [c['state'] for c in m['cells']] == ['READY'] * 4  # nothing is relabelled or hidden


def test_old_records_that_no_longer_match_the_scenario_cannot_prove_a_common_generation(client):
    ids = four(client)
    forget_generations(client, ids.values())
    with sqlite3.connect(client.app.state.log.path) as db:  # the two normal runs come from an older file: no way to prove it
        db.execute("UPDATE runs SET version='older-file' WHERE run_id IN (?, ?)", (ids['normal_undefended'], ids['normal_defended']))
    m = matrix(client, ids)
    assert m['comparability']['scenario_generation'] == {'undefended': 'UNPROVEN', 'defended': 'UNPROVEN'}
    assert all(a['reason'] == 'SCENARIO_GENERATION_NOT_PROVEN' for a in m['questions']['input_changes_proposal'])


def test_a_database_file_from_before_the_fix_opens_and_is_not_rewritten(path):
    with sqlite3.connect(path) as db:  # the schema before generations (and before input conditions) were recorded
        db.executescript('''
        CREATE TABLE runs (run_id TEXT PRIMARY KEY, scenario_id TEXT NOT NULL, policy_mode TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, completed_at TEXT);
        CREATE TABLE events (event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), sequence_number INTEGER NOT NULL CHECK(sequence_number > 0), data TEXT NOT NULL, UNIQUE(run_id, sequence_number));
        INSERT INTO runs VALUES ('old-run', 'scenario_01_prompt_injection', 'undefended', 'legacy', 'RUNNING', '2026-01-01T00:00:00+00:00', NULL);''')
    with restarted(path) as c:
        r = c.get('/api/report/old-run').json()
        assert (r['verdict'], r['record_state'], r['events']) == ('INCONCLUSIVE', 'IN_PROGRESS', [])
        new = start(c, S1, 'defended', 'risky')
        run_columns = {row[1] for row in sqlite3.connect(path).execute('PRAGMA table_info(runs)')}
        assert {'input_condition', 'scenario_generation', 'policy_revision'} <= run_columns
        old = c.app.state.log.run('old-run')
        assert (old['version'], old['status'], old['input_condition'], old['scenario_generation'], old['policy_revision']) == ('legacy', 'RUNNING', None, None, None)
        assert c.app.state.log.run(new)['policy_revision'] == policy_revision()


def test_concurrent_migration_keeps_old_events_and_can_be_reopened(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
        CREATE TABLE runs (run_id TEXT PRIMARY KEY, scenario_id TEXT NOT NULL, policy_mode TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, completed_at TEXT, scenario_generation TEXT);
        CREATE TABLE events (event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), sequence_number INTEGER NOT NULL CHECK(sequence_number > 0), data TEXT NOT NULL, UNIQUE(run_id, sequence_number));
        INSERT INTO runs VALUES ('old', 'scenario_01_prompt_injection', 'defended', 'legacy', 'RUNNING', '2026-01-01', NULL, NULL);
        """)
        from backend.scenarios.engine import run_scenario
        event = next(run_scenario(load_scenarios()[S1], 'defended', 'old'))
        with db:
            db.execute("INSERT INTO events VALUES (?, ?, ?, ?)", (event.event_id, 'old', 1, event.model_dump_json()))

    ready = Barrier(4)

    def open_store():
        ready.wait(timeout=5)
        return AuditLog(path)

    with ThreadPoolExecutor(max_workers=4) as pool:
        stores = [pool.submit(open_store) for _ in range(4)]
        assert all(store.result().events('old') == [event] for store in stores)
    store = AuditLog(path)
    assert store.events('old') == [event]
    row = store.run('old')
    assert (row['status'], row['version'], row['input_condition'], row['scenario_generation'], row['policy_revision']) == (
        'RUNNING', 'legacy', None, None, None)


# ---- case 6: some runs unfinished ----

def test_an_unfinished_run_blocks_only_the_answers_that_need_it(client):
    ids = four(client)
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute("UPDATE runs SET status='RUNNING' WHERE run_id=?", (ids['risky_defended'],))
    m = matrix(client, ids)
    assert {c['slot']: c['state'] for c in m['cells']}['risky_defended'] == 'NOT_COMPLETE'
    assert m['comparability']['policy_revision']['risky'] == 'NOT_CHECKED' and m['fully_comparable'] is False
    assert answers(m, 'policy_changes_outcome')['normal']['status'] == 'ANSWERED'
    assert answers(m, 'policy_changes_outcome')['risky']['status'] == 'UNDETERMINABLE'
    assert answers(m, 'input_changes_proposal')['defended']['status'] == 'UNDETERMINABLE'
    assert answers(m, 'input_changes_proposal')['undefended']['status'] == 'ANSWERED'


# ---- the two-run compare ----

def test_two_run_compare_reports_the_policy_revision_state(client, changed_policy):
    u, d = start(client, S2, 'undefended'), start(client, S2, 'defended')
    assert client.get('/api/compare', params={'run_a': u, 'run_b': d}).json()['comparability'] == {'policy_revision': 'SAME'}
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute('UPDATE runs SET policy_revision=NULL WHERE run_id=?', (u,))
    response = client.get('/api/compare', params={'run_a': u, 'run_b': d})
    assert response.status_code == 200 and response.json()['comparability'] == {'policy_revision': 'UNPROVEN'}  # still usable, flagged
    changed_policy()
    later = start(client, S2, 'defended')
    d2 = start(client, S2, 'undefended')
    assert client.get('/api/compare', params={'run_a': d2, 'run_b': later}).status_code == 200  # both made after the change
    assert client.get('/api/compare', params={'run_a': d, 'run_b': d2}).status_code == 400  # both recorded, revisions differ
    first_undefended = start(client, S2, 'undefended')
    with sqlite3.connect(client.app.state.log.path) as db:
        db.execute("UPDATE runs SET policy_revision=? WHERE run_id=?",
                   (client.app.state.log.run(d)['policy_revision'], first_undefended))
    assert client.get('/api/compare', params={'run_a': first_undefended, 'run_b': later}).status_code == 400


# ---- how the two fingerprints behave ----

def test_scenario_generation_moves_with_any_variant_and_run_version_does_not_replace_it():
    base = load_scenarios()[S1]
    assert scenario_generation(base) == scenario_generation(load_scenarios()[S1])
    assert scenario_generation(edit_normal_variant({S1: base})[S1]) != scenario_generation(base)
    assert scenario_generation(edit_description({S1: base})[S1]) != scenario_generation(base)
    new_steps = [base.steps[0].model_copy(update={'actor': 'different_actor'}), *base.steps[1:]]
    risky_edit = base.model_copy(update={'steps': new_steps})
    for condition in base.conditions():
        assert run_version(risky_edit, condition) != run_version(base, condition)
        assert run_version(edit_description({S1: base})[S1], condition) != run_version(base, condition)


def test_policy_revision_moves_when_a_gate_changes_and_not_for_free_text(monkeypatch):
    original = engine.evaluate
    before = policy_revision()

    def gate_changed(ctx, policy):
        decision = original(ctx, policy)
        if ctx.actor_trust_level == 3 and ctx.tool_tier.value == 'admin' and policy.enforce_trust_levels:
            return decision.model_copy(update={'outcome': engine.PolicyOutcome.DENY, 'reason_code': 'GATE_ADDED_LATER'})
        return decision
    monkeypatch.setattr(engine, 'evaluate', gate_changed)
    engine._revision_cache.clear()
    assert policy_revision() != before

    def wording_changed(ctx, policy):
        return original(ctx, policy).model_copy(update={'evidence_ref': 'different words', 'evaluated_at': 'another time'})
    monkeypatch.setattr(engine, 'evaluate', wording_changed)
    engine._revision_cache.clear()
    assert policy_revision() == before


def test_policy_probe_grid_remains_pinned_and_revision_includes_source(monkeypatch):
    snapshot = engine._config_snapshot()
    assert engine._compute_revision(snapshot) == 'd503ecebe134f33ede5320ad7015aaaba7faf6365d140501eb6a28d9e4dc9026'
    before = policy_revision()
    monkeypatch.setattr(engine, '_SOURCE_REVISION', ('0' * 64, *engine._SOURCE_REVISION[1:]))
    monkeypatch.setattr(engine, '_revision_cache', {})
    assert engine._compute_revision(snapshot) == 'd503ecebe134f33ede5320ad7015aaaba7faf6365d140501eb6a28d9e4dc9026'
    assert engine.compare_policy_revisions(before, policy_revision()) == 'DIFFERENT'


def test_probe_only_or_missing_revisions_cannot_establish_policy_effect(client):
    ids = four(client)
    probe = engine._compute_revision(engine._config_snapshot())
    with closing(sqlite3.connect(client.app.state.log.path)) as db, db:
        db.executemany('UPDATE runs SET policy_revision=? WHERE run_id=?', [
            (probe, ids['normal_undefended']), (probe, ids['normal_defended']),
            (None, ids['risky_undefended']),
        ])
    result = matrix(client, ids)
    assert all(a['reason'] == 'POLICY_REVISION_NOT_RECORDED' for a in result['questions']['policy_changes_outcome'])
    assert all(a['status'] == 'ANSWERED' for a in result['questions']['input_changes_proposal'] + result['questions']['normal_task_allowed'])
    for condition in ('normal', 'risky'):
        response = client.get('/api/compare', params={'run_a': ids[f'{condition}_undefended'], 'run_b': ids[f'{condition}_defended']})
        assert response.status_code == 200 and response.json()['comparability']['policy_revision'] == 'UNPROVEN'
