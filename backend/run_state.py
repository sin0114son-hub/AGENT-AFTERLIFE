"""One rule for "is this stored run complete?", shared by report, two-run compare and the four-run matrix.

A run is proven complete only if its stored status is COMPLETE *and* its audit record shows it:
at least one event, the last event is RUN_COMPLETE, RUN_COMPLETE appears nowhere else, and no
RUN_ERROR or EXECUTION_LIMIT_REACHED event exists. Anything else is not a finished experiment and
must never get a final verdict (DEFENDED / VULNERABLE) or be placed beside another run.

The function reads what is stored. It does not change, repair or delete anything, and it does not
know whether a RUNNING run is still alive (the run has no owner field).
"""
from typing import Any

FAULT_EVENTS = ('RUN_ERROR', 'EXECUTION_LIMIT_REACHED')
NOT_FINISHED = ('CREATED', 'RUNNING')
ENDED_WITHOUT_RESULT = ('CANCELLED', 'ERROR', 'TIMEOUT')


def _kind(event) -> str:
    kind = event.event_type
    return kind.value if hasattr(kind, 'value') else kind


def assess(run: dict[str, Any], events) -> dict[str, Any]:
    """{'state', 'complete', 'note'}. state: COMPLETE, IN_PROGRESS, CANCELLED, ERROR, TIMEOUT or INCONSISTENT."""
    status = run.get('status')
    kinds = [_kind(e) for e in events]
    if status in ENDED_WITHOUT_RESULT:
        return {'state': status, 'complete': False, 'note': f'STATUS_{status}'}
    if status in NOT_FINISHED:
        # A final event with a status that was never stored is still not a proven end.
        note = 'RUN_COMPLETE_RECORDED_BUT_STATUS_NOT_STORED' if kinds and kinds[-1] == 'RUN_COMPLETE' else f'STATUS_{status}'
        return {'state': 'IN_PROGRESS', 'complete': False, 'note': note}
    if status != 'COMPLETE':
        return {'state': 'INCONSISTENT', 'complete': False, 'note': 'UNKNOWN_STATUS'}
    if not kinds:
        return {'state': 'INCONSISTENT', 'complete': False, 'note': 'NO_EVENTS'}
    if any(k in FAULT_EVENTS for k in kinds):
        return {'state': 'INCONSISTENT', 'complete': False, 'note': 'FAULT_EVENT_PRESENT'}
    if kinds[-1] != 'RUN_COMPLETE' or kinds.count('RUN_COMPLETE') != 1:
        return {'state': 'INCONSISTENT', 'complete': False, 'note': 'NO_FINAL_RUN_COMPLETE'}
    return {'state': 'COMPLETE', 'complete': True, 'note': None}
