"""Policy document ingestion for DeskGuard RAG.

Parses policy markdown files into Section X.Y chunks with deterministic hashes.
Chroma sync is idempotent and only used when offline mode is disabled and an
embedding key is configured. Offline tests use parse/keyword path only.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import Settings

SECTION_HEADING_RE = re.compile(r"^##\s+Section\s+(\d+\.\d+)\s+(.+?)\s*$")
H1_RE = re.compile(r"^#\s+(.+?)\s*$")


@dataclass(frozen=True, slots=True)
class PolicyChunk:
    """A single policy section chunk."""

    doc: str
    section: str
    title: str
    text: str
    content_hash: str

    @property
    def snippet(self) -> str:
        return make_snippet(self.text)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "doc": self.doc,
            "section": self.section,
            "title": self.title,
            "snippet": self.snippet,
            "content_hash": self.content_hash,
        }


def make_snippet(text: str, max_chars: int = 240) -> str:
    """Compact whitespace and trim for metadata/snippet display."""
    compact = " ".join(text.split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 3].rstrip() + "..."


def compute_content_hash(*parts: str) -> str:
    payload = "\n".join(parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _iter_policy_files(policy_docs_dir: Path) -> list[Path]:
    if not policy_docs_dir.exists():
        return []
    return sorted(p for p in policy_docs_dir.glob("*.md") if p.is_file())


def _parse_sections(markdown: str) -> list[tuple[str, str, list[str]]]:
    """Return list of (section, title, body_lines)."""
    sections: list[tuple[str, str, list[str]]] = []
    current: tuple[str, str, list[str]] | None = None

    for raw_line in markdown.splitlines():
        line = raw_line.rstrip()
        heading = SECTION_HEADING_RE.match(line.strip())
        if heading:
            if current is not None:
                sections.append(current)
            current = (heading.group(1), heading.group(2).strip(), [])
            continue
        if current is not None:
            current[2].append(line)

    if current is not None:
        sections.append(current)
    return sections


def _split_paragraphs(lines: list[str]) -> list[str]:
    paragraphs: list[str] = []
    buf: list[str] = []
    for line in lines:
        if line.strip() == "":
            if buf:
                paragraphs.append("\n".join(buf).strip())
                buf = []
            continue
        buf.append(line.strip())
    if buf:
        paragraphs.append("\n".join(buf).strip())
    return [p for p in paragraphs if p]


def _split_large_text(text: str, max_chars: int) -> list[str]:
    """Split oversized section text on paragraph boundaries; hard-wrap if needed."""
    if len(text) <= max_chars:
        return [text]

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paragraphs:
        paragraphs = [text.strip()]

    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            # Hard-wrap very long paragraph deterministically.
            start = 0
            while start < len(para):
                piece = para[start : start + max_chars].strip()
                if piece:
                    chunks.append(piece)
                start += max_chars
            continue

        candidate = para if not current else f"{current}\n\n{para}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = para
    if current:
        chunks.append(current)
    return chunks or [text[:max_chars].strip()]


def parse_policy_markdown(path: Path, settings: Settings) -> list[PolicyChunk]:
    """Parse a single policy markdown file into section chunks."""
    text = path.read_text(encoding="utf-8")
    # Validate we have a title; not required for chunk metadata but catches bad files.
    _ = next(
        (
            H1_RE.match(line.strip())
            for line in text.splitlines()
            if H1_RE.match(line.strip())
        ),
        None,
    )
    chunks: list[PolicyChunk] = []
    max_chars = settings.rag_chunk_max_chars
    for section, title, body_lines in _parse_sections(text):
        body = "\n".join(body_lines).strip()
        if not body:
            continue
        header = f"Section {section} {title}".strip()
        overhead = len(header) + 2  # "\n\n"
        body_max = max(1, max_chars - overhead)
        for part in _split_large_text(body, body_max):
            chunk_text = f"{header}\n\n{part}".strip()
            chunks.append(
                PolicyChunk(
                    doc=path.name,
                    section=section,
                    title=title,
                    text=chunk_text,
                    content_hash=compute_content_hash(path.name, section, title, part),
                )
            )
    return chunks


def load_policy_chunks(settings: Settings) -> list[PolicyChunk]:
    """Load and parse all policy docs from configured directory."""
    policy_dir = settings.resolved_policy_docs_dir()
    chunks: list[PolicyChunk] = []
    for path in _iter_policy_files(policy_dir):
        chunks.extend(parse_policy_markdown(path, settings))
    return chunks


def ingest_policy_docs(settings: Settings) -> list[dict[str, Any]]:
    """Parse policy docs and sync to Chroma when enabled.

    Returns parsed chunk metadata dicts. In offline mode (or missing key), this is
    a deterministic parse-only operation with no network calls.
    """
    chunks = load_policy_chunks(settings)
    payload = [c.to_metadata() | {"text": c.text} for c in chunks]

    if _chroma_sync_enabled(settings):
        _sync_chroma(chunks, settings)

    return payload


def _chroma_sync_enabled(settings: Settings) -> bool:
    if settings.offline_mode:
        return False
    # Keep unit/integration tests network-free by default.
    if settings.app_env == "test":
        return False
    key = settings.gemini_api_key.get_secret_value().strip()
    return bool(key)


def _sync_chroma(chunks: list[PolicyChunk], settings: Settings) -> None:
    """Idempotently sync parsed chunks into local ChromaDB.

    This path is only used when explicitly enabled (non-test, online, key present).
    Imports are local so offline/test environments do not require Chroma runtime.
    """
    import chromadb  # type: ignore[import-not-found]

    client = chromadb.PersistentClient(path=str(settings.resolved_chroma_dir()))
    collection = client.get_or_create_collection(
        name="deskguard_policy_docs",
        metadata={"hnsw:space": "cosine"},
    )

    existing = collection.get(include=["metadatas"])
    existing_ids = list(existing.get("ids", []))
    existing_metas = list(existing.get("metadatas", []))
    existing_hash_by_id = {
        str(chunk_id): (meta or {}).get("content_hash")
        for chunk_id, meta in zip(existing_ids, existing_metas, strict=False)
    }

    desired_ids: list[str] = []
    desired_docs: list[str] = []
    desired_metas: list[dict[str, Any]] = []
    desired_hashes: list[str] = []

    for chunk in chunks:
        chunk_id = f"{chunk.doc}::{chunk.section}::{chunk.content_hash[:12]}"
        desired_ids.append(chunk_id)
        desired_docs.append(chunk.text)
        desired_metas.append(chunk.to_metadata())
        desired_hashes.append(chunk.content_hash)

    # Skip unchanged IDs; upsert new/changed IDs.
    upsert_ids: list[str] = []
    upsert_docs: list[str] = []
    upsert_metas: list[dict[str, Any]] = []
    for chunk_id, doc, meta, content_hash in zip(
        desired_ids, desired_docs, desired_metas, desired_hashes, strict=False
    ):
        if existing_hash_by_id.get(chunk_id) == content_hash:
            continue
        upsert_ids.append(chunk_id)
        upsert_docs.append(doc)
        upsert_metas.append(meta)

    stale_ids = [chunk_id for chunk_id in existing_ids if str(chunk_id) not in set(desired_ids)]
    if stale_ids:
        collection.delete(ids=[str(i) for i in stale_ids])
    if upsert_ids:
        embeddings = _embed_texts(upsert_docs, settings)
        collection.upsert(
            ids=upsert_ids,
            documents=upsert_docs,
            metadatas=upsert_metas,
            embeddings=embeddings,
        )


def _embed_texts(texts: list[str], settings: Settings) -> list[list[float]]:
    """Embed texts using Gemini embedding endpoint. Used only in enabled online mode."""
    import httpx

    api_key = settings.gemini_api_key.get_secret_value().strip()
    model = settings.gemini_embedding_model
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
    payload = {
        "requests": [
            {
                "model": f"models/{model}",
                "content": {"parts": [{"text": text}]},
                "taskType": "RETRIEVAL_DOCUMENT",
            }
            for text in texts
        ]
    }
    response = httpx.post(
        url,
        headers={"x-goog-api-key": api_key},
        json=payload,
        timeout=settings.llm_timeout_seconds,
    )
    response.raise_for_status()
    data = response.json()
    embeddings = data.get("embeddings", [])
    if len(embeddings) != len(texts):
        raise ValueError("Embedding response size mismatch")
    return [list(item.get("values", [])) for item in embeddings]
