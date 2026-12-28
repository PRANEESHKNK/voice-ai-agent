"""Whole calls through the real LangGraph, with checks in both databases."""

import pytest

from app.agents.calling_agent import CallNotAllowed, CustomerNotFound
from app.database.mongo import get_agent_log
from app.services.calls import CallClosed, CallFailed, get_call_service
from tests.scenarios import NO_ANSWER, booking, escalation, last_line, play, responses, visit


def nodes(call):
    return [step["node"] for step in call["path"]]


def test_confirm_flow_saves_everything():
    call = play(get_call_service(), "C001", ["1", "My washing machine is not draining", "Near City Mall", "yes"])
    assert call["outcome"] == "confirmed" and nodes(call)[-2:] == ["decision_agent", "schedule_generation"]
    row = visit("C001")
    assert (row.status, row.appliance_problem, row.address_landmark) == ("confirmed", "Washing machine is not draining", "Near City Mall")
    assert booking("C001").status == "confirmed" and len(responses(call["call_id"])) == 4
    assert set(call["details"]) == {"customer_id", "appliance_problem", "address_landmark", "preferred_time_slot", "language",
                                    "urgency", "confidence", "requires_human", "missing_fields"}
    db = get_agent_log().db
    assert len(db.call_transcripts.find_one({"call_id": call["call_id"]})["messages"]) == len(call["messages"])
    assert db.extracted_details.find_one({"call_id": call["call_id"]})["preferred_time_slot"] == "10:00-12:00"
    assert db.agent_decisions.find_one({"call_id": call["call_id"]})["reason"] == "Customer confirmed and the technician is available."
    assert db.execution_runs.count_documents({"call_id": call["call_id"], "status": "ok"}) == 5


def test_hindi_reschedule_flow():
    call = play(get_call_service(), "C004", ["3", "शाम को", "मशीन में पानी नहीं निकल रहा है", "बड़े मंदिर के पास"])
    assert call["outcome"] == "rescheduled" and booking("C004").time_slot == "16:00-18:00"
    assert call["details"]["language"] == "Hindi" and "धन्यवाद" in last_line(call)
    assert [d["decision"] for d in call["decisions"]] == ["assigned", "waiting_list_assigned"]


def test_cancel_gives_the_slot_to_the_waiting_list():
    call = play(get_call_service(), "C002", ["2"])
    assert call["outcome"] == "cancelled" and visit("C002").status == "cancelled" and booking("C002") is None
    assert booking("W001").technician_id == "T002" and booking("W001").status == "held"
    # The new customer gets a normal call and can confirm.
    assert play(get_call_service(), "W001", ["1", "फ्रिज ठंडा नहीं कर रहा", "स्कूल के पास", "हाँ"])["outcome"] == "confirmed"


def test_changed_mind_then_cancel():
    call = play(get_call_service(), "C003", ["1", "Actually, I will not be home.", "2"])
    assert call["outcome"] == "cancelled" and visit("C003").status == "cancelled"


def test_changed_mind_on_a_later_call():
    play(get_call_service(), "C001", ["1", "not draining", "Near City Mall", "yes"])
    play(get_call_service(), "C001", ["Actually I will not be home", NO_ANSWER])
    assert visit("C001").status == "human_review" and booking("C001").status == "held"


def test_silence_does_not_undo_an_earlier_confirmation():
    play(get_call_service(), "C001", ["1", "not draining", "Near City Mall", "yes"])
    assert play(get_call_service(), "C001", [NO_ANSWER])["outcome"] == "no_change"
    assert visit("C001").status == "confirmed" and booking("C001").status == "confirmed"


def test_third_missed_call_goes_to_a_human():
    calls = [play(get_call_service(), "C002", [NO_ANSWER]) for _ in range(3)]
    assert [c["outcome"] for c in calls] == ["no_answer", "no_answer", "human_handoff"]
    assert visit("C002").status == "human_review"


def test_three_invalid_inputs_go_to_a_human():
    assert play(get_call_service(), "C001", ["7", "9", "blah"])["handoff"]["code"] == "invalid_input"


def test_unclear_details_go_to_a_human():
    call = play(get_call_service(), "C001", ["1", "I don't know", "not sure", "hmm"])
    assert call["handoff"]["code"] == "unclear_details"


def test_customer_asks_for_a_person():
    call = play(get_call_service(), "C001", ["1", "Can I talk to a real person?"])
    assert call["handoff"]["code"] == "customer_request" and escalation(call["call_id"])["status"] == "open"


def test_another_date_goes_to_a_human():
    assert play(get_call_service(), "C001", ["3", "day after tomorrow please"])["handoff"]["code"] == "other_date"


def test_full_slot_then_accepts_the_alternative():
    call = play(get_call_service(), "C010", ["3", "2 to 4", "TV has no picture", "opposite SBI bank", "yes"])
    assert call["outcome"] == "confirmed" and booking("C010").time_slot == "16:00-18:00"


def test_full_slot_then_declines():
    call = play(get_call_service(), "C010", ["3", "2 to 4", "TV has no picture", "opposite SBI bank", "no"])
    assert call["handoff"]["code"] == "no_suitable_slot"


def test_faq_answer_then_the_call_goes_on():
    call = play(get_call_service(), "C001", ["What are your working hours?"])
    assert call["status"] == "waiting_for_customer" and call["retrievals"][0]["sources"] == ["FAQ-01"]
    assert "10:00 AM and 6:00 PM" in last_line(call) and "press 1" in last_line(call)


def test_emergency_at_the_menu():
    call = play(get_call_service(), "C001", ["there is smoke coming from the machine"])
    assert call["handoff"]["priority"] == "urgent" and "decision_agent" not in nodes(call)


def test_a_paused_call_survives_a_restart():
    service = get_call_service()
    call = play(service, "C001", ["1", "not draining"])
    get_call_service.cache_clear()  # a new service object, as after a server restart
    call = get_call_service().reply(call["call_id"], {"type": "speech", "value": "Near City Mall"})
    assert call["details"]["address_landmark"] == "Near City Mall"


def test_calls_that_are_not_allowed():
    service = get_call_service()
    with pytest.raises(CustomerNotFound):
        service.start("C999")
    ended = play(service, "C002", ["2"])
    with pytest.raises(CallNotAllowed):
        service.start("C002")
    with pytest.raises(CallClosed):
        service.reply(ended["call_id"], {"type": "keypress", "value": "1"})
    old = service.start("C001")
    service.start("C001")
    with pytest.raises(CallClosed):
        service.reply(old["call_id"], {"type": "keypress", "value": "1"})


def test_a_crash_hands_the_case_to_a_human(monkeypatch):
    service = get_call_service()
    call = play(service, "C001", ["1", "not draining", "Near City Mall"])
    monkeypatch.setattr("app.services.scheduling.book", lambda *_: 1 / 0)
    with pytest.raises(CallFailed):
        service.reply(call["call_id"], {"type": "speech", "value": "yes"})
    assert visit("C001").status == "human_review" and escalation(call["call_id"])["code"] == "system_error"
    assert get_agent_log().db.execution_runs.find_one({"status": "error"})["error"].startswith("ZeroDivisionError")


def test_build_schedule_reviews_every_visit():
    service = get_call_service()
    play(service, "C001", ["1", "not draining", "Near City Mall", "yes"])
    play(service, "C002", ["2"])
    play(service, "C006", ["1", "burning smell"])
    decisions = {d["customer_id"]: d for d in service.build_schedule()["decisions"] if d["customer_id"] != "-"}
    assert len(decisions) == 11 and all(d["reason"] for d in decisions.values())
    assert {c: decisions[c]["decision"] for c in ("C001", "C002", "C003", "C006", "W001")} == {
        "C001": "assigned", "C002": "cancelled", "C003": "held", "C006": "human_handoff", "W001": "held"}


def test_graph_connects_the_three_agents():
    edges = {(e.source, e.target) for e in get_call_service().graph.get_graph().edges}
    assert {("calling_agent", "detail_agent"), ("detail_agent", "decision_agent"), ("detail_agent", "human_handoff"),
            ("decision_agent", "schedule_generation"), ("release_slot", "decision_agent")} <= edges

