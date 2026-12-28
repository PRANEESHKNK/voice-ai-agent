"""Embeddings for the knowledge base.

With a Gemini key we use Gemini embeddings. Without one we use LocalEmbeddings:
a small feature-hashing model that runs offline. It understands shared words, not
deep meaning, so a short Hindi-to-English word list links the two languages.
"""

import hashlib
import logging
import math
import re
from collections import Counter

import numpy as np
from langchain_core.embeddings import Embeddings

from app.config.settings import get_settings
from app.services.language_rules import normalise

logger = logging.getLogger(__name__)

STOP_WORDS = set(
    "a an the is are was be do does did i you we they it my your our me us of for to in on at and or if can could will "
    "would please tell about have has there this that with what which how when who much many any "
    "क्या है हैं का की के को में से पर मेरा मेरी आप आपका आपके मुझे hai hain ka ki ke ko mein se par kya aap mera meri".split()
)
# Different words for the same idea become one token.
SAME_IDEA = {
    "price": "cost charge charges fee fees rate amount rupees kitna kitne खर्च खर्चा कीमत दाम चार्ज कितना कितने",
    "hour": "hours timing timings open opening close closing समय टाइम घंटे samay",
    "repair": "repairs fix fixing service services मरम्मत ठीक theek",
    "refrigerator": "fridge फ्रिज", "washing": "washer वॉशिंग वाशिंग", "conditioner": "ac एसी",
    "cancel": "cancellation cancelling कैंसल रद्द", "reschedule": "rescheduling postpone बदलने बदल",
    "warranty": "guarantee गारंटी वारंटी", "pay": "payment paying upi cash card भुगतान पैसे",
    "home": "house घर ghar", "part": "parts spare genuine original असली पुर्जे", "slot": "slots स्लॉट",
    "visit": "visiting appointment विजिट", "policy": "policies rule rules नीति नियम", "work": "working काम",
    "appliance": "appliances उपकरण", "technician": "technicians तकनीशियन", "call": "phone फोन", "prepare": "तैयारी",
}
TOKEN_FOR = {word: idea for idea, words in SAME_IDEA.items() for word in words.split()}


def tokens(text: str) -> list[str]:
    words = [w for w in re.findall(r"[\w\u0900-\u097f]+", normalise(text)) if w not in STOP_WORDS]
    singular = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]
    return [TOKEN_FOR.get(full, TOKEN_FOR.get(short, short)) for full, short in zip(words, singular)]


class LocalEmbeddings(Embeddings):
    """Hash words and word pairs into a fixed-size, unit-length vector.

    Rare words weigh more than common ones (IDF). Without this, "Do you repair laptops?"
    would match every document that contains the word "repair".
    """

    def __init__(self, size: int = 1024) -> None:
        self.size = size
        self.total = 0
        self.seen_in: Counter[str] = Counter()

    def _weight(self, word: str) -> float:
        return math.log((self.total + 1) / (self.seen_in[word] + 1)) + 0.1

    def embed_query(self, text: str) -> list[float]:
        vector = np.zeros(self.size, dtype="float32")
        words = tokens(text)
        features = [(w, self._weight(w)) for w in dict.fromkeys(words)]
        features += [(" ".join(pair), 0.3) for pair in zip(words, words[1:])]
        for feature, weight in features:
            digest = int.from_bytes(hashlib.md5(feature.encode()).digest()[:8], "big")
            vector[digest % self.size] += weight if digest >> 63 else -weight
        length = np.linalg.norm(vector)
        return (vector / length if length else vector).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.total = len(texts)
        self.seen_in = Counter(word for text in texts for word in set(tokens(text)))
        return [self.embed_query(text) for text in texts]


def get_embeddings() -> tuple[Embeddings, str]:
    settings = get_settings()
    if settings.use_gemini:
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        embeddings = GoogleGenerativeAIEmbeddings(
            model=settings.gemini_embedding_model, google_api_key=settings.google_api_key)
        try:
            embeddings.embed_query("test")
            return embeddings, settings.gemini_embedding_model
        except Exception:  # any Gemini problem should leave the demo working
            logger.exception("Gemini embeddings failed; using the local embeddings")
    return LocalEmbeddings(), "local-hashing"
