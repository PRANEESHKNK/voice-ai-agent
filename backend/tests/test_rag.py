"""Retrieval, and above all: no invented answers."""

import json

import pytest

from app.config.settings import DATA_DIR
from app.rag.knowledge_base import KnowledgeBase, get_knowledge_base
from app.schemas.details import CustomerDetails, GroundedAnswer
from app.services.llm import LanguageModel


@pytest.mark.parametrize(("question", "source", "words"), [
    ("What are your working hours?", "FAQ-01", "10:00 AM"), ("आपके काम करने का समय क्या है?", "FAQ-01", "सुबह 10"),
    ("Is there a cancellation fee?", "FAQ-06", "free of charge"), ("How much is drain pump cleaning?", "PRICE-02", "Rs 499 to Rs 699"),
    ("fridge gas refill price?", "PRICE-04", "Rs 1800 to Rs 2400"), ("विज़िट चार्ज कितना है?", "PRICE-01", "Rs 299"),
    ("Do you repair fridges?", "FAQ-03", "refrigerators"),
])
def test_known_answers_have_a_source(question, source, words):
    answer = get_knowledge_base().answer(question)
    assert answer.answered and answer.sources == [source] and words in answer.text


@pytest.mark.parametrize("question", [
    "How much will the repair cost?", "How much will my washing machine repair cost?", "कितना खर्चा आएगा?",
    "What does a compressor replacement cost?", "Do you repair laptops?", "Do you give discounts for seniors?", "What is the capital of France?",
])
def test_unknown_questions_are_not_answered(question):
    answer = get_knowledge_base().answer(question)
    assert not answer.answered and answer.text == "" and answer.retrieved


def test_an_invented_amount_is_rejected():
    class Liar(LanguageModel):
        def answer(self, *_):
            return GroundedAnswer(answerable=True, answer="It costs Rs 5000.", source_ids=["PRICE-02"])

    assert not KnowledgeBase(Liar()).answer("How much is drain pump cleaning?").answered


def test_training_examples_match_the_schema():
    lines = (DATA_DIR / "training_examples.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10
    rows = [CustomerDetails.model_validate_json(json.loads(line)["messages"][2]["content"]) for line in lines]
    assert {r.language for r in rows} == {"English", "Hindi"} and {r.urgency for r in rows} == {"normal", "urgent"}
    for r in rows:
        assert r.missing_fields == [f for f in ("appliance_problem", "address_landmark", "preferred_time_slot") if getattr(r, f) is None]
