"""The LLM path, with a fake chat model. No network and no key."""

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.schemas.details import ExtractedReply, IntentResult
from app.services.llm import LanguageModel


class FakeModel(GenericFakeChatModel):
    """Returns prepared results where Gemini would return structured output."""

    result: object = None
    calls: list = []

    def with_structured_output(self, schema, **_):
        def respond(prompt):
            self.calls.append(prompt.to_string())
            if isinstance(self.result, Exception):
                raise self.result
            return schema.model_validate(self.result) if isinstance(self.result, dict) else self.result
        return RunnableLambda(respond)


def model(result) -> LanguageModel:
    return LanguageModel(FakeModel(messages=iter([AIMessage("")]), result=result, calls=[]), name="fake-gemini")


def test_a_good_model_answer_is_used():
    llm = model({"intent": "cancel", "language": "English"})
    assert llm.classify_intent("I changed my plans, leave it", "Press 1...") == IntentResult(intent="cancel", language="English")
    assert llm.last_engine == "fake-gemini" and "leave it" in llm._model.calls[0]


def test_network_error_falls_back_to_the_rules():
    llm = model(TimeoutError("no network"))
    assert llm.classify_intent("please cancel", "").intent == "cancel"
    assert llm.last_engine == "offline-rules" and len(llm._model.calls) == 2  # one retry


def test_invalid_json_falls_back_to_the_rules():
    for broken in (None, {"intent": "dance", "language": "English"}):
        llm = model(broken)
        assert llm.classify_intent("please cancel", "").intent == "cancel" and llm.last_engine == "offline-rules"


def test_model_cannot_turn_a_vague_time_into_a_slot():
    llm = model({"preferred_time_slot": "14:00-16:00", "time_phrase": "after lunch", "confidence": 0.99})
    assert llm.extract_details("Come sometime after lunch, maybe.", "", None).preferred_time_slot is None


def test_model_cannot_miss_an_emergency_or_an_opt_out():
    llm = model({"appliance_problem": "Smell", "is_emergency": False, "confidence": 0.9})
    assert llm.extract_details("There is a burning smell", "", None).is_emergency
    assert model({"intent": "confirm", "language": "English"}).classify_intent("Do not call me again", "").intent == "opt_out"


def test_made_up_values_are_cleaned():
    found = ExtractedReply(preferred_time_slot="09:00-11:00", address_landmark="unknown", appliance_problem=" ")
    assert (found.preferred_time_slot, found.address_landmark, found.appliance_problem) == (None, None, None)
