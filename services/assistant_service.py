"""Grounded agricultural assistant.

Architecture
------------
``AssistantProvider`` is the interface the API depends on. The default
``RetrievalProvider`` answers only from the curated knowledge base
(knowledge/agri_kb.json + disease information) using TF-IDF retrieval with
cosine similarity. When the best match scores below
``settings.ASSISTANT_MIN_SCORE`` it says it is unsure and refers the farmer
to an expert instead of guessing.

``LLMProvider`` shows how an LLM can be plugged in later without changing
views or templates: it retrieves the same passages and passes them to a
configurable completion function (dotted path in ASSISTANT_LLM_BACKEND,
API keys read from the environment by that backend). Until configured, the
factory falls back to retrieval.
"""
from __future__ import annotations

import importlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

from django.conf import settings

logger = logging.getLogger("agriveer.assistant")


@dataclass
class Answer:
    text: str
    grounded: bool
    confidence: float
    sources: list = field(default_factory=list)
    related: list = field(default_factory=list)
    provider: str = "retrieval"

    def as_dict(self):
        return {"answer": self.text, "grounded": self.grounded, "confidence": round(self.confidence, 3),
                "sources": self.sources, "related_questions": self.related, "provider": self.provider}


class AssistantProvider(Protocol):
    name: str

    def answer(self, question: str, history: list[dict] | None = None) -> Answer: ...


def _normalise(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s\-]", " ", text)
    # light stemming for common plural / verb forms
    return " ".join(re.sub(r"(ies|es|s|ing|ed)$", "", w) if len(w) > 4 else w for w in text.split())


@lru_cache(maxsize=1)
def _index():
    from sklearn.feature_extraction.text import TfidfVectorizer

    kb = json.loads((settings.KNOWLEDGE_DIR / "agri_kb.json").read_text(encoding="utf-8"))
    docs = []
    for e in kb["entries"]:
        docs.append({"id": e["id"], "topic": e["topic"], "question": e["question"], "answer": e["answer"],
                     "source": e["source"], "text": " ".join([e["question"]] * 2 + e["tags"] * 2 + [e["answer"]])})
    diseases = json.loads((settings.KNOWLEDGE_DIR / "diseases.json").read_text(encoding="utf-8"))
    for key, d in diseases.items():
        if key.startswith("_") or d.get("is_healthy"):
            continue
        ans = (f"{d['display_name']} ({d['pathogen']}). Symptoms: {' '.join(d['symptoms'])} "
               f"Prevention: {' '.join(d['prevention'][:3])} Management: {' '.join(d['management'][:2])}")
        docs.append({"id": f"disease-{key}", "topic": "Plant diseases", "question": f"What is {d['display_name']}?",
                     "answer": ans, "source": "Agri Veer disease information (diseases.json)",
                     "text": " ".join([d["display_name"]] * 3 + [d["crop"], d["pathogen"] or ""] + d["symptoms"])})
    vec = TfidfVectorizer(preprocessor=_normalise, ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
    matrix = vec.fit_transform([d["text"] for d in docs])
    return vec, matrix, docs, kb["_meta"]["fallback"]


def retrieve(question: str, k: int = 3) -> list[tuple[dict, float]]:
    from sklearn.metrics.pairwise import cosine_similarity

    vec, matrix, docs, _ = _index()
    sims = cosine_similarity(vec.transform([question]), matrix)[0]
    order = sims.argsort()[::-1][:k]
    return [(docs[i], float(sims[i])) for i in order]


class RetrievalProvider:
    name = "retrieval"

    def answer(self, question: str, history=None) -> Answer:
        question = (question or "").strip()
        hits = retrieve(question, k=4)
        fallback = _index()[3]
        best_doc, best = hits[0] if hits else (None, 0.0)
        min_score = settings.ASSISTANT_MIN_SCORE
        if best_doc is None or best < min_score:
            related = [h[0]["question"] for h in hits if h[1] > min_score / 2][:3]
            return Answer(text=fallback, grounded=False, confidence=best, related=related, provider=self.name)
        text = best_doc["answer"]
        if best < min_score * 1.6:
            text = "I'm not fully certain this matches your question, but here is the closest verified information: " + text
        related = [h[0]["question"] for h in hits[1:] if h[1] >= min_score][:3]
        return Answer(text=text, grounded=True, confidence=best, provider=self.name,
                      sources=[{"id": best_doc["id"], "topic": best_doc["topic"], "title": best_doc["question"],
                                "reference": best_doc["source"]}], related=related)


class LLMProvider:
    """Retrieval-augmented LLM provider (optional, disabled by default).

    ASSISTANT_LLM_BACKEND must be a dotted path to a callable
    ``complete(system: str, prompt: str) -> str``. The callable is responsible
    for reading its own API key from the environment.
    """

    name = "llm"

    def __init__(self, backend_path: str):
        module, _, attr = backend_path.rpartition(".")
        self.complete = getattr(importlib.import_module(module), attr)
        self.fallback = RetrievalProvider()

    def answer(self, question: str, history=None) -> Answer:
        hits = [h for h in retrieve(question, k=4) if h[1] >= settings.ASSISTANT_MIN_SCORE]
        if not hits:
            return self.fallback.answer(question, history)
        context = "\n\n".join(f"[{d['id']}] {d['answer']}" for d, _ in hits)
        system = ("You are an agricultural assistant. Answer ONLY using the provided context. If the context does not "
                  "answer the question, say you are unsure and recommend consulting a local agricultural expert. "
                  "Never give pesticide or fertilizer doses.")
        try:
            text = self.complete(system, f"Context:\n{context}\n\nQuestion: {question}")
        except Exception:
            logger.exception("LLM backend failed; falling back to retrieval")
            return self.fallback.answer(question, history)
        return Answer(text=text, grounded=True, confidence=hits[0][1], provider=self.name,
                      sources=[{"id": d["id"], "topic": d["topic"], "title": d["question"], "reference": d["source"]}
                               for d, _ in hits[:2]])


def get_provider() -> AssistantProvider:
    if settings.ASSISTANT_PROVIDER == "llm":
        backend = os.environ.get("ASSISTANT_LLM_BACKEND")
        if backend:
            try:
                return LLMProvider(backend)
            except Exception:
                logger.exception("Could not initialise LLM provider %s; using retrieval", backend)
        else:
            logger.warning("ASSISTANT_PROVIDER=llm but ASSISTANT_LLM_BACKEND is not set; using retrieval")
    return RetrievalProvider()


def suggested_questions() -> list[str]:
    return [
        "How do I choose the right crop for my field?",
        "What does soil pH mean for my crop?",
        "How can I prevent rice blast?",
        "When should I irrigate my crop?",
        "Should I spray pesticide if rain is expected?",
        "How should I read the price forecast?",
        "What are biofertilizers?",
        "What is alternate wetting and drying in rice?",
    ]
