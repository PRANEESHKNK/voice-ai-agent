"""RAG: retrieve FAQ and price documents with FAISS, then answer only from them."""

import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import faiss
import numpy as np
from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda

from app.database.seed import read_data
from app.rag.embeddings import LocalEmbeddings, get_embeddings
from app.schemas.details import GroundedAnswer
from app.services.language_rules import APPLIANCES, detect_language, has, normalise
from app.services.llm import LanguageModel, get_language_model

logger = logging.getLogger(__name__)

TOP_K = 3
# Lowest similarity (0 to 1) at which the offline mode trusts its best match.
LOCAL_MIN_SCORE = 0.38
PRICE_QUESTION = r"\b(price|cost|charges?|fees?|how much|rate|kitn[ae]|kharcha)\b|कितन[ाे]|कीमत|खर्च|दाम|चार्ज"
# "Is there a cancellation fee?" is about a policy, so the FAQ may answer it.
POLICY_WORDS = r"cancel|re-?schedul|कैंसल|रद्द|समय बदल"


@dataclass
class Answer:
    answered: bool
    text: str
    is_price_question: bool
    sources: list[str] = field(default_factory=list)
    retrieved: list[dict[str, Any]] = field(default_factory=list)


def load_documents() -> list[Document]:
    documents = [
        Document(
            page_content=f"{f['question']} {f['question_hi']} {f['answer']} {f['answer_hi']}",
            metadata={**f, "kind": "faq", "title": f["question"], "file": "faq.json"},
        )
        for f in read_data("faq")
    ]
    for p in read_data("price_list"):
        price = f"Rs {p['min_price']}" if p["min_price"] == p["max_price"] else f"Rs {p['min_price']} to Rs {p['max_price']}"
        name = p["service"] if p["appliance"] == "any" else f"{p['appliance'].capitalize()} - {p['service']}"
        documents.append(Document(
            page_content=f"Price: {name} costs {price}. {' '.join(p['match_terms'])}",
            metadata={**p, "kind": "price", "title": name, "price": price, "file": "price_list.json"},
        ))
    return documents


class KnowledgeBase:
    def __init__(self, model: LanguageModel) -> None:
        self.model = model
        self.documents = load_documents()
        self.embeddings, self.embedding_name = get_embeddings()
        # FAQ questions are indexed on their own in local mode: a long answer adds
        # words that would hide the match between two short questions.
        self.is_local = isinstance(self.embeddings, LocalEmbeddings)
        texts, self.owner = [], []
        for position, document in enumerate(self.documents):
            m = document.metadata
            if self.is_local and m["kind"] == "faq":
                parts = [m["question"], m["question_hi"], *m["also_asked"], f"{m['question']} {m['answer']}"]
            elif self.is_local:
                parts = [f"price {m['title']}", *(f"price {term}" for term in m["match_terms"])]
            else:
                parts = [document.page_content]
            texts += parts
            self.owner += [position] * len(parts)
        vectors = self._unit(self.embeddings.embed_documents(texts))
        # Inner product of unit vectors = cosine similarity.
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)

    @staticmethod
    def _unit(rows: list[list[float]]) -> np.ndarray:
        vectors = np.asarray(rows, dtype="float32")
        lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(lengths == 0, 1, lengths)

    def retrieve(self, question: str, k: int = TOP_K) -> list[tuple[Document, float]]:
        scores, rows = self.index.search(self._unit([self.embeddings.embed_query(question)]), self.index.ntotal)
        best: dict[int, float] = {}
        for score, row in zip(scores[0], rows[0]):
            best.setdefault(self.owner[row], float(score))  # rows arrive best first
        return [(self.documents[i], score) for i, score in list(best.items())[:k]]

    def matching_prices(self, question: str) -> list[Document]:
        """Price entries that the question really names.

        Similar wording is not enough for a price. "Washing machine repair" is close to
        "washing machine drain pump cleaning", but it is not the same job.
        """
        q = normalise(question)
        asked = {name.lower() for pattern, name in APPLIANCES[:-1] if re.search(pattern, q)}
        return [
            d for d in self.documents
            if d.metadata["kind"] == "price"
            and any(re.search(rf"(?<!\w){re.escape(normalise(t))}", q) for t in d.metadata["match_terms"])
            and (d.metadata["appliance"] == "any" or not asked or d.metadata["appliance"] in asked)
        ]

    def answer(self, question: str) -> Answer:
        """Traced as one 'retrieval_qa' step in LangSmith."""
        return RunnableLambda(self._answer, name="retrieval_qa").invoke(question)

    def _answer(self, question: str) -> Answer:
        language = detect_language(question)
        q = normalise(question)
        price_question = has(q, PRICE_QUESTION) and not has(q, POLICY_WORDS)
        found = RunnableLambda(self.retrieve, name="faiss_retrieval").invoke(question)
        retrieved = [{"id": d.metadata["id"], "title": d.metadata["title"], "file": d.metadata["file"],
                      "score": round(score, 3)} for d, score in found]
        documents = [d for d, _ in found]

        if price_question:
            documents = self.matching_prices(question)
            if not documents:
                return Answer(False, "", True, [], retrieved)
        else:
            faqs = [(d, score) for d, score in found if d.metadata["kind"] == "faq"]
            if self.is_local and (not faqs or faqs[0][1] < LOCAL_MIN_SCORE):
                return Answer(False, "", False, [], retrieved)
            documents = [d for d, _ in faqs] if self.is_local else documents

        def offline() -> GroundedAnswer:
            if price_question:
                lines = "; ".join(f"{d.metadata['title']}: {d.metadata['price']}" for d in documents)
                text = f"हमारी सूची के अनुसार: {lines}." if language == "Hindi" else f"According to our price list: {lines}."
                return GroundedAnswer(answerable=True, answer=text, source_ids=[d.metadata["id"] for d in documents])
            top = documents[0].metadata
            if top["kind"] != "faq":
                return GroundedAnswer(answerable=False, answer="")
            return GroundedAnswer(answerable=True, answer=top["answer_hi" if language == "Hindi" else "answer"],
                                  source_ids=[top["id"]])

        reply = self.model.answer(question, language, documents, offline)
        known = {d.metadata["id"] for d in documents}
        sources = [s for s in reply.source_ids if s in known]
        if not reply.answerable or not reply.answer or not sources or not self._numbers_supported(reply.answer, documents):
            return Answer(False, "", price_question, [], retrieved)
        return Answer(True, reply.answer, price_question, sources, retrieved)

    @staticmethod
    def _numbers_supported(answer: str, documents: list[Document]) -> bool:
        """Reject an answer with an amount that no retrieved document contains."""
        allowed = set(re.findall(r"\d+", " ".join(d.page_content for d in documents).replace(",", "")))
        amounts = {n for n in re.findall(r"\d+", answer.replace(",", "")) if int(n) >= 100}
        if amounts - allowed:
            logger.warning("Rejected an answer with unsupported amounts: %s", amounts - allowed)
        return amounts <= allowed


@lru_cache
def get_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase(get_language_model())
