"""Hindi and English understanding with the offline rules."""

import pytest

from app.services.language_rules import classify_intent, detect_language, extract_details, is_emergency, parse_time


@pytest.mark.parametrize(("text", "problem", "landmark", "slot"), [
    ("My washing machine is not draining, near City Mall, 10 to 12", "Washing machine is not draining", "Near City Mall", "10:00-12:00"),
    ("मशीन में पानी नहीं निकल रहा है", "Machine not draining", None, None),
    ("Near the main temple, around 10 AM.", None, "Near the main temple", "10:00-12:00"),
    ("एसी से पानी टपक रहा है, पुलिस स्टेशन के सामने, शाम 5 बजे", "Air conditioner leaking", "पुलिस स्टेशन के सामने", "16:00-18:00"),
    ("मेरा घर बड़े मंदिर के पास है, सुबह 11 बजे आइए", None, "बड़े मंदिर के पास", "10:00-12:00"),
    ("AC se paani leak ho raha hai, ghar bus stand ke paas hai", "Air conditioner leaking", "bus stand ke paas", None),
])
def test_extraction(text, problem, landmark, slot):
    found = extract_details(text)
    assert (found.appliance_problem, found.address_landmark, found.preferred_time_slot) == (problem, landmark, slot)


@pytest.mark.parametrize("text", ["Fridge", "I don't know", "पता नहीं", "hello"])
def test_nothing_is_invented(text):
    found = extract_details(text, "appliance_problem")
    assert found.appliance_problem is None and found.address_landmark is None and found.preferred_time_slot is None


@pytest.mark.parametrize(("text", "kind", "slot"), [
    ("around 10 AM", "slot", "10:00-12:00"), ("4 to 6", "slot", "16:00-18:00"), ("2-4 pm", "slot", "14:00-16:00"),
    ("2 से 4 बजे", "slot", "14:00-16:00"), ("शाम को", "slot", "16:00-18:00"), ("after 4 pm", "slot", "16:00-18:00"),
    ("Come sometime after lunch, maybe.", "ambiguous", None), ("दोपहर में", "ambiguous", None), ("10 or 2", "ambiguous", None),
    ("I am not free in the morning", "ambiguous", None), ("morning is not possible", "ambiguous", None),
    ("8 pm", "closed", None), ("day after tomorrow", "other_date", None), ("परसों", "other_date", None), ("City Mall", "none", None),
])
def test_time(text, kind, slot):
    result = parse_time(text, bare_number_is_time=True)
    assert (result.kind, result.slot) == (kind, slot)


@pytest.mark.parametrize(("text", "expected"), [
    ("There is a burning smell", True), ("मशीन में से जलने की बदबू आ रही है", True), ("smoke is coming out", True),
    ("machine se jalne ki badbu aa rahi hai", True), ("It gave me an electric shock", True), ("फ्रिज से धुआँ निकल रहा है", True),
    ("There is no burning smell, it just does not spin", False), ("Near the fire station", False), ("मंदिर के आगे", False),
])
def test_emergency(text, expected):
    assert is_emergency(text) is expected


@pytest.mark.parametrize(("text", "intent"), [
    ("Actually, I will not be home", "not_home"), ("मैं कल घर पर नहीं रहूंगा", "not_home"), ("Do not call me again", "opt_out"),
    ("कृपया मुझे दोबारा कॉल मत करना", "opt_out"), ("I want to talk to a human", "request_human"), ("मुझे कैंसल करना है", "cancel"),
    ("don't cancel it", "confirm"), ("What is your cancellation policy?", "ask_question"), ("Can you come at 4 pm?", "provide_details"),
    ("कितना खर्चा आएगा?", "ask_question"), ("हाँ ठीक है", "confirm"), ("no", "decline"),
])
def test_intent(text, intent):
    assert classify_intent(text).intent == intent


def test_language():
    assert [detect_language(t) for t in ("Near City Mall", "सिटी मॉल", "ghar mandir ke paas hai")] == ["English", "Hindi", "Hindi"]
