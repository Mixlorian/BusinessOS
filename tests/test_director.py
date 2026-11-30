import json

import pytest

from businessos.director import parse_proposals


def test_valid_plan():
    result = parse_proposals('[{"agent":"03","prompt":"Analizar costes","priority":80}]')
    assert result[0].agent == "03"
    assert result[0].priority == 80
    assert parse_proposals("[]") == ()


@pytest.mark.parametrize("plan", [
    {},
    [{"agent": "00", "prompt": "Plan", "priority": 1}],
    [{"agent": "99", "prompt": "Plan", "priority": 1}],
    [{"agent": "03", "prompt": "Plan", "priority": True}],
    [{"agent": "03", "prompt": "Plan", "priority": 101}],
    [{"agent": "03", "prompt": "", "priority": 1}],
    [{"agent": "03", "prompt": "Plan", "priority": 1}] * 2,
    [{"agent": "03", "prompt": "Plan", "priority": 1}] * 4,
])
def test_invalid_plan(plan):
    with pytest.raises(ValueError):
        parse_proposals(json.dumps(plan))
