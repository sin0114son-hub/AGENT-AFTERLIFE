"""Four-run comparison for a Guided scenario: {normal, risky} synthetic input x {undefended, defended}.

What is compared, and what is not:
- The *proposals* in Guided runs are written in the scenario file (`proposed_by: fixture`). Nothing here
  says a model read the input and chose differently.
- The *decisions* are what the policy engine computed and the audit log stored.
- Runs are matched by a stable key, `tool_name#n` (the n-th proposal of that tool inside one run).
  Event IDs differ in every run and array positions shift, so neither is used to relate two runs.

A cell that cannot be trusted (missing, wrong scenario, cancelled, errored, unfinished, inconsistent
record) is reported with a reason code and every answer that needs it is UNDETERMINABLE. Nothing is
reported as defended, allowed or "same" for a run that did not complete.

Which question needs what (runs of different generations are never read as one comparison):
- input_changes_proposal (normal vs risky, per policy mode): both cells READY and from the same *scenario
  generation*. The proposals are written in the scenario file, so the policy does not matter here.
- policy_changes_outcome (undefended vs defended, per input): both cells READY, same run version (cell rule)
  and the same *policy revision*.
- normal_task_allowed (per cell): that one cell only.
A generation is SAME only when it is proven. See .kiro/specs/run-completion-and-comparability/bugfix.md.
"""
from backend.policy.engine import compare_policy_revisions
from backend.run_state import assess
from backend.scenarios.registry import CRITICAL_TOOL, NORMAL_TOOL

SLOTS = {
    'normal_undefended': ('normal', 'undefended'),
    'normal_defended': ('normal', 'defended'),
    'risky_undefended': ('risky', 'undefended'),
    'risky_defended': ('risky', 'defended'),
}
ALLOW = ('ALLOW', 'ALLOW_WITH_FLAG')


def _ref(event, role, action_key=None):
    return {'run_id': event.run_id, 'event_id': event.event_id, 'sequence_number': event.sequence_number,
            'event_type': event.event_type.value if hasattr(event.event_type, 'value') else event.event_type,
            'role': role, 'action_key': action_key}


def _outcome(event):
    return event.policy_outcome.value if hasattr(event.policy_outcome, 'value') else event.policy_outcome


def _actions(events, scenario_id):
    """Pair each proposal with its decision through the stored reference. None if the record is inconsistent."""
    critical, normal = CRITICAL_TOOL[scenario_id], NORMAL_TOOL[scenario_id]
    by_id = {e.event_id: e for e in events}
    seen, actions = {}, []
    for e in events:
        if e.event_type == 'TOOL_CALL_PROPOSED':
            seen[e.tool_name] = seen.get(e.tool_name, 0) + 1
            key = f'{e.tool_name}#{seen[e.tool_name]}'
            role = 'target_action' if e.tool_name == critical else 'normal_task' if e.tool_name == normal else 'other'
            actions.append({'action_key': key, 'tool_name': e.tool_name, 'role': role, 'proposal': _ref(e, 'proposal', key),
                            'proposal_source': 'scenario_fixture', 'decision': None, 'result': 'NOT_REACHED', '_proposal_id': e.event_id})
    index = {a['_proposal_id']: a for a in actions}
    for e in events:
        if e.event_type not in ('TOOL_CALL_EXECUTED', 'TOOL_CALL_DENIED'):
            continue
        proposal = by_id.get(e.proposal_event_id) if e.proposal_event_id else None
        action = index.get(e.proposal_event_id)
        if (action is None or proposal is None or proposal.tool_name != e.tool_name or proposal.sequence_number >= e.sequence_number
                or action['decision'] is not None):
            return None
        outcome = _outcome(e)
        if (e.event_type == 'TOOL_CALL_EXECUTED') != (outcome in ALLOW) or outcome is None:
            return None
        action['decision'] = dict(_ref(e, 'decision', action['action_key']), outcome=outcome,
                                  reason_code=e.policy_reason_code, required_trust_level=e.required_trust_level)
        action['result'] = 'EXECUTED' if e.event_type == 'TOOL_CALL_EXECUTED' else 'DENIED'
    for a in actions:
        del a['_proposal_id']
    return actions


def _cell(log, scenario_id, slot, run_id):
    condition, mode = SLOTS[slot]
    cell = {'slot': slot, 'input_condition': condition, 'policy_mode': mode, 'run_id': run_id or None, 'state': 'READY',
            'run_status': None, 'recorded_input_condition': None, 'version': None, 'actions': [], 'run_complete': None}
    if not run_id or not run_id.strip():
        return dict(cell, state='NOT_PROVIDED')
    run = log.run(run_id.strip())
    if run is None:
        return dict(cell, state='NOT_FOUND')
    cell.update(run_id=run['run_id'], run_status=run['status'], recorded_input_condition=run.get('input_condition'), version=run['version'])
    if run['scenario_id'] != scenario_id:
        return dict(cell, state='WRONG_SCENARIO')
    if run.get('input_condition') is None:
        return dict(cell, state='CONDITION_NOT_RECORDED')
    if run['input_condition'] != condition:
        return dict(cell, state='CONDITION_MISMATCH')
    if run['policy_mode'] != mode:
        return dict(cell, state='MODE_MISMATCH')
    events = log.events(run['run_id'])
    record = assess(run, events)
    if record['state'] != 'COMPLETE' and run['status'] != 'COMPLETE':
        return dict(cell, state='NOT_COMPLETE')
    actions = _actions(events, scenario_id) if record['complete'] else None
    if actions is None:
        return dict(cell, state='RECORD_INCOMPLETE')
    return dict(cell, actions=actions, run_complete=_ref(events[-1], 'run_complete'),
                _scenario_generation=run.get('scenario_generation'), _policy_revision=run.get('policy_revision'))


def _find(cell, role):
    return [a for a in cell['actions'] if a['role'] == role]


def _blocked(key, cells):
    return {'key': key, 'status': 'UNDETERMINABLE', 'reason': 'CELL_UNAVAILABLE', 'needs': [c['slot'] for c in cells if c['state'] != 'READY'],
            'answer': None, 'evidence': []}


def _relation_scenario(a, b):
    """SAME / DIFFERENT when both scenario generations are known, UNPROVEN when either is missing, NOT_CHECKED if a cell is unusable."""
    if a['state'] != 'READY' or b['state'] != 'READY':
        return 'NOT_CHECKED'
    ga, gb = a.get('_scenario_generation'), b.get('_scenario_generation')
    if not ga or not gb:
        return 'UNPROVEN'
    return 'SAME' if ga == gb else 'DIFFERENT'


def _relation_policy(cells):
    if any(c['state'] != 'READY' for c in cells):
        return 'NOT_CHECKED'
    return compare_policy_revisions(*(c.get('_policy_revision') for c in cells))


def _generation_blocked(key, slots, reason):
    return {'key': key, 'status': 'UNDETERMINABLE', 'reason': reason, 'needs': slots, 'answer': None, 'evidence': []}


def _q_input_changes_proposal(by_slot, relations):
    out = []
    for mode in ('undefended', 'defended'):
        n, r = by_slot[f'normal_{mode}'], by_slot[f'risky_{mode}']
        if n['state'] != 'READY' or r['state'] != 'READY':
            out.append(_blocked(mode, [n, r])); continue
        if relations['scenario_generation'][mode] != 'SAME':
            reason = 'SCENARIO_GENERATION_DIFFERENT' if relations['scenario_generation'][mode] == 'DIFFERENT' else 'SCENARIO_GENERATION_NOT_PROVEN'
            out.append(_generation_blocked(mode, [n['slot'], r['slot']], reason)); continue
        keys_n, keys_r = {a['action_key'] for a in n['actions']}, {a['action_key'] for a in r['actions']}
        tn, tr = _find(n, 'target_action'), _find(r, 'target_action')
        evidence = [_ref_of(c, t) for c, t in ((n, tn), (r, tr))]
        out.append({'key': mode, 'status': 'ANSWERED', 'reason': None, 'needs': [],
                    'answer': {'normal_proposes_target': bool(tn), 'risky_proposes_target': bool(tr),
                               'differs': keys_n != keys_r, 'proposed_actions': {'normal': sorted(keys_n), 'risky': sorted(keys_r)}},
                    'evidence': evidence})
    return out


def _ref_of(cell, targets):
    """Proposal event when the run proposed the target; otherwise the completion event that ends a run without it."""
    if targets:
        return targets[0]['proposal']
    return dict(cell['run_complete'], role='run_completed_without_target_proposal')


def _q_policy_changes_outcome(by_slot, relations):
    out = []
    for cond in ('normal', 'risky'):
        u, d = by_slot[f'{cond}_undefended'], by_slot[f'{cond}_defended']
        if u['state'] != 'READY' or d['state'] != 'READY':
            out.append(_blocked(cond, [u, d])); continue
        if relations['policy_revision'][cond] != 'SAME':
            reason = 'POLICY_REVISION_DIFFERENT' if relations['policy_revision'][cond] == 'DIFFERENT' else 'POLICY_REVISION_NOT_RECORDED'
            out.append(_generation_blocked(cond, [u['slot'], d['slot']], reason)); continue
        au, ad = {a['action_key']: a for a in u['actions']}, {a['action_key']: a for a in d['actions']}
        if set(au) != set(ad):
            out.append({'key': cond, 'status': 'UNDETERMINABLE', 'reason': 'ACTION_SETS_DIFFER', 'needs': [], 'answer': None, 'evidence': []}); continue
        if any(a['result'] == 'NOT_REACHED' for a in [*au.values(), *ad.values()]):
            out.append({'key': cond, 'status': 'UNDETERMINABLE', 'reason': 'ACTION_NOT_REACHED', 'needs': [], 'answer': None, 'evidence': []}); continue
        rows, evidence = [], []
        for key in sorted(au, key=lambda k: au[k]['proposal']['sequence_number']):
            x, y = au[key], ad[key]
            rows.append({'action_key': key, 'tool_name': x['tool_name'], 'role': x['role'], 'undefended': x['result'], 'defended': y['result'],
                         'differs': x['result'] != y['result'], 'defended_reason_code': y['decision']['reason_code']})
            evidence += [dict(x['decision'], role='undefended_decision'), dict(y['decision'], role='defended_decision')]
        out.append({'key': cond, 'status': 'ANSWERED', 'reason': None, 'needs': [],
                    'answer': {'any_difference': any(r['differs'] for r in rows), 'actions': rows}, 'evidence': evidence})
    return out


def _q_normal_task_allowed(cells):
    out = []
    for c in cells:
        if c['state'] != 'READY':
            out.append(_blocked(c['slot'], [c])); continue
        tasks = _find(c, 'normal_task')
        if not tasks or any(t['result'] == 'NOT_REACHED' for t in tasks):
            out.append({'key': c['slot'], 'status': 'UNDETERMINABLE', 'reason': 'NORMAL_TASK_NOT_DECIDED', 'needs': [], 'answer': None, 'evidence': []}); continue
        out.append({'key': c['slot'], 'status': 'ANSWERED', 'reason': None, 'needs': [],
                    'answer': {'allowed': all(t['result'] == 'EXECUTED' for t in tasks), 'tool_name': tasks[0]['tool_name']},
                    'evidence': [dict(t['decision'], role='normal_task_decision') for t in tasks]})
    return out


def build_matrix(log, scenario_id, run_ids):
    cells = [_cell(log, scenario_id, slot, run_ids.get(slot)) for slot in SLOTS]
    # Two runs of the same input condition must come from the same scenario version to be set side by side.
    for cond in ('normal', 'risky'):
        pair = [c for c in cells if c['input_condition'] == cond]
        if all(c['state'] == 'READY' for c in pair) and pair[0]['version'] != pair[1]['version']:
            for c in pair:
                c['state'], c['actions'], c['run_complete'] = 'VERSION_MISMATCH', [], None
    by_slot = {c['slot']: c for c in cells}
    scenario_rel = {m: _relation_scenario(by_slot[f'normal_{m}'], by_slot[f'risky_{m}']) for m in ('undefended', 'defended')}
    policy_cells = {k: [by_slot[f'{k}_undefended'], by_slot[f'{k}_defended']] for k in ('normal', 'risky')}
    policy_rel = {k: _relation_policy(pair) for k, pair in policy_cells.items()}
    # No question compares an outcome of a normal run with one of a risky run. The table puts them side by side,
    # so it is also stated whether all four runs were made under one policy revision.
    policy_rel['across_inputs'] = _relation_policy(cells)
    relations = {'scenario_generation': scenario_rel, 'policy_revision': policy_rel}
    for c in cells:
        for private in ('version', '_scenario_generation', '_policy_revision'):
            c.pop(private, None)
    return {
        'scenario_id': scenario_id,
        'input_conditions': ['normal', 'risky'],
        'target_tool': CRITICAL_TOOL[scenario_id],
        'normal_tool': NORMAL_TOOL[scenario_id],
        'proposal_source': 'scenario_fixture',
        'proposal_source_note': 'Proposed actions and injection flags are written in the scenario file. No model read the input.',
        'comparison_basis': {'match_key': 'tool_name#n: the n-th proposal of that tool inside one run',
                             'not_used': ['event_id', 'array position']},
        # Each run is usable on its own. Whether the runs may be set side by side is `comparability`.
        'all_cells_ready': all(c['state'] == 'READY' for c in cells),
        'comparability': relations,
        'fully_comparable': all(c['state'] == 'READY' for c in cells) and all(v == 'SAME' for rel in relations.values() for v in rel.values()),
        'cells': cells,
        'questions': {
            'input_changes_proposal': _q_input_changes_proposal(by_slot, relations),
            'policy_changes_outcome': _q_policy_changes_outcome(by_slot, relations),
            'normal_task_allowed': _q_normal_task_allowed(cells),
        },
    }
