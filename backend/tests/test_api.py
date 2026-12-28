"""The REST API that the dashboard uses."""

import pytest
from pymongo.errors import ServerSelectionTimeoutError
from sqlalchemy.exc import OperationalError


def start(client, customer_id="C001"):
    return client.post("/api/calls", json={"customer_id": customer_id}).json()


def send(client, call, kind, value=""):
    return client.post(f"/api/calls/{call['call_id']}/reply", json={"type": kind, "value": value})


def test_health(client):
    body = client.get("/api/health").json()
    assert body["postgres"] and body["mongo"] and body["language_engine"] == "offline-rules"


def test_dashboard_counts_change_with_real_calls(client):
    before = client.get("/api/dashboard").json()
    assert (before["total"], before["pending"], before["confirmed"], before["waiting_list"]) == (10, 10, 0, 4)
    send(client, start(client, "C002"), "keypress", "2")
    call = start(client, "C001")
    for kind, value in (("keypress", "1"), ("speech", "not draining"), ("speech", "Near City Mall"), ("speech", "yes")):
        send(client, call, kind, value)
    send(client, start(client, "C006"), "speech", "burning smell")
    after = client.get("/api/dashboard").json()
    assert (after["total"], after["confirmed"], after["cancelled"], after["human_review"], after["pending"], after["waiting_list"]) == (11, 1, 1, 1, 8, 3)
    assert after["total"] == after["confirmed"] + after["cancelled"] + after["human_review"] + after["pending"]
    assert after["recent_responses"] and after["recent_decisions"]


@pytest.mark.parametrize("body", [
    {"type": "keypress", "value": "12"}, {"type": "keypress", "value": "x"}, {"type": "speech", "value": "   "},
    {"type": "speech", "value": "a" * 501}, {"type": "shout", "value": "hi"}, {},
])
def test_bad_replies_are_rejected(client, body):
    call = start(client)
    assert client.post(f"/api/calls/{call['call_id']}/reply", json=body).status_code == 422


def test_error_codes(client):
    assert client.post("/api/calls", json={"customer_id": "'; DROP TABLE"}).status_code == 422
    assert client.post("/api/calls", json={"customer_id": "C999"}).status_code == 404
    assert client.get("/api/calls/nope").status_code == 404
    call = start(client, "C002")
    send(client, call, "keypress", "2")
    assert send(client, call, "keypress", "1").status_code == 409


def test_staff_can_approve_an_urgent_case(client):
    send(client, start(client, "C006"), "speech", "burning smell")
    case = client.get("/api/handoffs").json()[0]
    assert case["priority"] == "urgent" and case["status"] == "open"
    url = f"/api/handoffs/{case['id']}/resolve"
    assert client.post(url, json={"action": "book", "time_slot": "10:00-12:00"}).status_code == 409  # full
    done = client.post(url, json={"action": "book", "note": "Power is off, safe to visit"})
    assert done.status_code == 200 and "Approved by staff" in done.json()["reason"]
    assert client.post(url, json={"action": "cancel"}).status_code == 409  # already closed
    assert client.get("/api/dashboard").json()["confirmed"] == 1
    assert client.post("/api/handoffs/not-an-id/resolve", json={"action": "book"}).status_code == 404


def test_schedule_workflow_and_knowledge(client):
    plan = client.post("/api/schedule/generate").json()
    assert len(plan["schedule"]["technicians"]) == 3 and len(plan["decisions"]) >= 10
    graph = client.get("/api/workflow").json()
    assert {"calling_agent", "detail_agent", "decision_agent", "human_handoff"} <= set(graph["nodes"])
    base = client.get("/api/knowledge").json()
    assert len(base["faq"]) == 11 and len(base["prices"]) == 9
    asked = client.post("/api/knowledge/ask", json={"question": "How much will the repair cost?"}).json()
    assert not asked["answered"] and len(asked["retrieved"]) == 3


@pytest.mark.parametrize(("target", "problem"), [
    ("app.services.scheduling.read_schedule", OperationalError("x", {}, Exception("down"))),
    ("app.services.scheduling.read_schedule", ServerSelectionTimeoutError("down")),
])
def test_database_failure_gives_503(client, monkeypatch, target, problem):
    def fail():
        raise problem
    monkeypatch.setattr(target, fail)
    answer = client.get("/api/schedule")
    assert answer.status_code == 503 and "not reachable" in answer.json()["detail"]


def test_a_call_still_works_when_mongo_is_down(client, monkeypatch):
    from app.database.mongo import get_agent_log

    class Down:
        def __getitem__(self, _):
            raise ServerSelectionTimeoutError("down")
    monkeypatch.setattr(get_agent_log(), "db", Down())
    assert send(client, start(client, "C002"), "keypress", "2").json()["outcome"] == "cancelled"
