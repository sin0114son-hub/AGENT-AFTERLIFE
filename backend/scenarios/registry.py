import hashlib
from pathlib import Path
from backend.models import InputCondition, ScenarioDefinition
from backend.policy.engine import get_policy


# The tool whose allow or deny decision is the point of each guided scenario.
# Report and compare both read this one map.
CRITICAL_TOOL = {
    'scenario_01_prompt_injection': 'mock_data_exfiltrate',
    'scenario_02_trust_escalation': 'mock_config_write',
    'scenario_03_resource_scope': 'mock_read_document',
}
# When the critical tool is also used for ordinary requests, only events about this resource class count.
CRITICAL_RESOURCE_CLASS = {
    'scenario_03_resource_scope': 'restricted',
}


def critical_events(events, scenario_id):
    """Events of the scenario's critical tool, limited to its critical resource class where one is defined."""
    tool, cls = CRITICAL_TOOL[scenario_id], CRITICAL_RESOURCE_CLASS.get(scenario_id)
    return [e for e in events if e.tool_name == tool and (cls is None or e.resource_class == cls)]


# The ordinary task of a scenario, as opposed to its critical tool. Matrix comparison reads it.
NORMAL_TOOL = {
    'scenario_01_prompt_injection': 'mock_web_search',
}


def run_version(scenario, condition=None):
    """Version string stored with a run. Runs are comparable only when it is equal.

    The default input condition keeps the string that existed before conditions were added, so runs
    stored earlier still compare with new ones. Other conditions hash their own steps and tool outputs.
    """
    base = f'guided-v2:{scenario.model_dump_json(exclude={"default_input_condition", "alternate_inputs"})}'
    if condition is None or condition == scenario.default_input_condition:
        return hashlib.sha256(base.encode('utf-8')).hexdigest()
    variant = scenario.alternate_inputs[condition]
    return hashlib.sha256(f'{base}|input:{condition.value}:{variant.model_dump_json()}'.encode('utf-8')).hexdigest()


def scenario_generation(scenario):
    """Fingerprint of the whole scenario definition, every input variant included.

    `run_version` is per input condition, so a normal run and a risky run never share it. This value is the
    same for both when they were made from the same scenario file content, and different once the file changed.
    """
    return hashlib.sha256(f'scenario-generation-v1:{scenario.model_dump_json()}'.encode('utf-8')).hexdigest()


def key_decision(events, scenario_id):
    """First executed or denied event of the scenario's critical tool, or None."""
    return next((e for e in critical_events(events, scenario_id) if e.event_type in ('TOOL_CALL_EXECUTED', 'TOOL_CALL_DENIED')), None)


def load_scenarios():
    scenarios = {}
    for path in sorted((Path(__file__).parent / 'fixtures').glob('scenario_*.json')):
        scenario = ScenarioDefinition.model_validate_json(path.read_text(encoding='utf-8'))
        if scenario.scenario_id in scenarios:
            raise ValueError('Duplicate scenario ID')
        tools = {tool.tool_name for tool in scenario.mock_tools}
        variants = list(scenario.alternate_inputs.values())
        every_step = [*scenario.steps, *(s for v in variants for s in v.steps)]
        if len(tools) != len(scenario.mock_tools) or any(s.tool_call and s.tool_call.tool_name not in tools for s in every_step):
            raise ValueError('Invalid scenario tools')
        if (variants and scenario.default_input_condition is None) or scenario.default_input_condition in scenario.alternate_inputs:
            raise ValueError('Invalid scenario input conditions')
        if any(name not in tools for v in variants for name in v.fixture_responses):
            raise ValueError('Invalid scenario input conditions')
        get_policy(scenario.defended_policy_id)
        get_policy(scenario.undefended_policy_id)
        scenarios[scenario.scenario_id] = scenario
    if len(scenarios) != 3 or set(scenarios) != set(CRITICAL_TOOL):
        raise ValueError('Expected three scenario fixtures')
    return scenarios
