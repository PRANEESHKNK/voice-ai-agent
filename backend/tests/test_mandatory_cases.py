"""The eight cases from the assignment."""

import pytest

from app.services.calls import get_call_service
from tests.scenarios import SCENARIOS, Scenario, play


@pytest.mark.parametrize("case", SCENARIOS, ids=lambda c: f"case{c.number}")
def test_case(case: Scenario) -> None:
    service = get_call_service()
    evidence = case.check(play(service, case.customer_id, case.steps), service)
    assert evidence.passed, evidence.actual
