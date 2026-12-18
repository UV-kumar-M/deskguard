"""Policy retriever with offline keyword fallback and optional Chroma+Gemini path."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from app.ai.rag.ingest import PolicyChunk, load_policy_chunks
from app.core.config import Settings

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_CITATION_SECTION_RE = re.compile(r"\bSection\s+(\d+\.\d+)\b")
# Generic query words that should not by themselves ground a policy answer.
_QUERY_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "can",
        "do",
        "for",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "or",
        "policy",
        "the",
        "to",
        "was",
        "what",
        "when",
        "where",
        "who",
        "why",
        "with",
    }
)
_MIN_QUERY_TOKEN_LEN = 2


class RetrievalError(ValueError):
    """Raised when retrieval cannot produce grounded policy evidence."""


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """Structured retrieval hit."""

    doc: str
    section: str
    snippet: str
    score: float

    @property
    def citation(self) -> str:
        return format_citation(self.doc, self.section)

    def to_dict(self) -> dict[str, Any]:
        return {
            "doc": self.doc,
            "section": self.section,
            "snippet": self.snippet,
            "score": round(self.score, 6),
        }


def format_citation(doc: str, section: str) -> str:
    """Render policy citation as required by spec (no section symbol)."""
    section_clean = section.replace("§", "").strip()
    match = _CITATION_SECTION_RE.search(f"Section {section_clean}")
    section_num = match.group(1) if match else section_clean
    return f"{doc}, Section {section_num}"


def refusal_message() -> str:
    """Clean refusal for out-of-scope or ungrounded policy questions."""
    return (
        "I can only answer using DeskGuard policy documents and I don't have enough "
        "policy evidence for that request. Please ask about VPN access, software requests, "
        "password/MFA resets, or security policy topics."
    )


def retrieve_policy_chunks(
    query: str,
    settings: Settings,
    *,
    top_k: int | None = None,
    min_score: float | None = None,
    require_match: bool = False,
) -> list[dict[str, Any]]:
    """Retrieve top policy chunks.

    Uses Gemini embeddings + Chroma when online and configured; otherwise uses a
    deterministic keyword scorer over the same parsed Section X.Y chunks.
    """
    clean_query = (query or "").strip()
    if not clean_query:
        if require_match:
            raise RetrievalError(refusal_message())
        return []

    k = top_k if top_k is not None else settings.rag_top_k
    threshold = min_score if min_score is not None else settings.rag_min_score

    chunks = load_policy_chunks(settings)
    if not chunks:
        if require_match:
            raise RetrievalError(refusal_message())
        return []

    if _online_embedding_enabled(settings):
        try:
            results = _retrieve_with_chroma(clean_query, chunks, settings, k=k)
        except Exception:
            # Fail safe to deterministic offline scorer.
            results = _retrieve_keyword(clean_query, chunks, k=k)
    else:
        results = _retrieve_keyword(clean_query, chunks, k=k)

    filtered = [r for r in results if r.score >= threshold]
    filtered.sort(key=lambda r: (-r.score, r.doc, r.section))
    filtered = filtered[:k]

    if require_match and not filtered:
        raise RetrievalError(refusal_message())
    return [r.to_dict() for r in filtered]


def _online_embedding_enabled(settings: Settings) -> bool:
    if settings.offline_mode or settings.app_env == "test":
        return False
    return bool(settings.gemini_api_key.get_secret_value().strip())


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _meaningful_query_terms(query: str) -> list[str]:
    tokens = _tokenize(query)
    terms = [
        t for t in tokens if len(t) >= _MIN_QUERY_TOKEN_LEN and t not in _QUERY_STOPWORDS
    ]
    # Fallback: if query is all stopwords/short tokens, keep original tokens.
    return terms or tokens


def _retrieve_keyword(query: str, chunks: list[PolicyChunk], *, k: int) -> list[RetrievalResult]:
    query_tokens = _meaningful_query_terms(query)
    if not query_tokens:
        return []

    docs_tokens = [_tokenize(c.text + " " + c.title + " " + c.doc) for c in chunks]
    n_docs = len(chunks)
    df: dict[str, int] = {}
    query_terms = set(query_tokens)
    for token in query_terms:
        df[token] = sum(1 for toks in docs_tokens if token in toks)

    scored: list[RetrievalResult] = []
    for chunk, toks in zip(chunks, docs_tokens, strict=False):
        if not toks:
            continue
        tf: dict[str, int] = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        doc_len = len(toks)
        avg_len = (sum(len(t) for t in docs_tokens) / n_docs) if n_docs else doc_len
        score = 0.0
        matched_terms: set[str] = set()
        for term in query_terms:
            term_tf = tf.get(term, 0)
            if term_tf <= 0:
                continue
            matched_terms.add(term)
            # BM25-lite deterministic score.
            idf = math.log(
                1 + ((n_docs - df.get(term, 0) + 0.5) / (df.get(term, 0) + 0.5))
            )
            denom = term_tf + 1.2 * (1 - 0.75 + 0.75 * (doc_len / (avg_len or 1)))
            score += idf * ((term_tf * 2.2) / (denom or 1))

        if not matched_terms:
            continue
        coverage = len(matched_terms) / max(len(query_terms), 1)
        normalized = 1 - math.exp(-score)
        final = min(1.0, max(0.0, (0.85 * normalized) + (0.15 * coverage)))
        # Require stronger evidence for multi-term queries to avoid spurious matches
        # (e.g. "leave" in "leave printed..." must not ground "parental leave policy").
        min_final = 0.12
        min_matched = 1 if len(query_terms) <= 1 else min(2, len(query_terms))
        min_coverage = 1.0 if len(query_terms) <= 1 else (2 / len(query_terms))
        if len(matched_terms) < min_matched or coverage < min_coverage or final < min_final:
            continue
        scored.append(
            RetrievalResult(
                doc=chunk.doc,
                section=chunk.section,
                snippet=chunk.snippet,
                score=final,
            )
        )

    scored.sort(key=lambda r: (-r.score, r.doc, r.section))
    return scored[:k]


def _retrieve_with_chroma(
    query: str,
    chunks: list[PolicyChunk],
    settings: Settings,
    *,
    k: int,
) -> list[RetrievalResult]:
    """Query local Chroma collection; falls back to keyword on any issue."""
    import chromadb  # type: ignore[import-not-found]

    client = chromadb.PersistentClient(path=str(settings.resolved_chroma_dir()))
    collection = client.get_or_create_collection(
        name="deskguard_policy_docs",
        metadata={"hnsw:space": "cosine"},
    )
    # Ensure collection has data (idempotent ingest already parsed chunks).
    count = collection.count()
    if count == 0:
        # Sync on demand; no-op when not enabled.
        from app.ai.rag.ingest import ingest_policy_docs

        ingest_policy_docs(settings)
        count = collection.count()
        if count == 0:
            return _retrieve_keyword(query, chunks, k=k)

    query_embedding = _embed_query(query, settings)
    res = collection.query(
        query_embeddings=[query_embedding],
        n_results=max(k, 1),
        include=["metadatas", "distances", "documents"],
    )
    metadatas = (res.get("metadatas") or [[]])[0]
    distances = (res.get("distances") or [[]])[0]
    documents = (res.get("documents") or [[]])[0]

    results: list[RetrievalResult] = []
    for meta, dist, doc_text in zip(metadatas, distances, documents, strict=False):
        if not isinstance(meta, dict):
            continue
        # Chroma cosine distance: 0 identical, 1 orthogonal, 2 opposite.
        # Cosine similarity is 1 - distance, clamped to [0, 1].
        try:
            distance = float(dist)
        except (TypeError, ValueError):
            distance = 1.0
        similarity = min(1.0, max(0.0, 1.0 - distance))
        snippet = str(meta.get("snippet") or "")
        if not snippet:
            snippet = " ".join(str(doc_text).split())[:240]
        results.append(
            RetrievalResult(
                doc=str(meta.get("doc") or ""),
                section=str(meta.get("section") or ""),
                snippet=snippet,
                score=similarity,
            )
        )
    # Filter invalid rows defensively.
    results = [r for r in results if r.doc and r.section]
    results.sort(key=lambda r: (-r.score, r.doc, r.section))
    return results[:k]


def _embed_query(query: str, settings: Settings) -> list[float]:
    import httpx

    api_key = settings.gemini_api_key.get_secret_value().strip()
    model = settings.gemini_embedding_model
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"
    payload = {
        "model": f"models/{model}",
        "content": {"parts": [{"text": query}]},
        "taskType": "RETRIEVAL_QUERY",
    }
    response = httpx.post(
        url,
        headers={"x-goog-api-key": api_key},
        json=payload,
        timeout=settings.llm_timeout_seconds,
    )
    response.raise_for_status()
    data = response.json()
    values = ((data.get("embedding") or {}).get("values")) or []
    return [float(v) for v in values]
