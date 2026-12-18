"""Offline tests for policy RAG ingestion and retrieval (Feature 4 / T034)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.ai.rag.ingest import ingest_policy_docs, parse_policy_markdown
from app.ai.rag.retriever import (
    RetrievalError,
    format_citation,
    retrieve_policy_chunks,
)
from app.core.config import Settings


def _settings(policy_docs_dir: Path) -> Settings:
    return Settings(
        _env_file=None,
        APP_ENV="test",
        OFFLINE_MODE=True,
        POLICY_DOCS_DIR=str(policy_docs_dir),
        CHROMA_DIR=str(policy_docs_dir / ".chroma"),
        RAG_TOP_K=4,
        RAG_MIN_SCORE=0.2,
        RAG_CHUNK_MAX_CHARS=1200,
    )


def _write_policy(path: Path, title: str, body: str) -> None:
    path.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")


def test_parse_policy_chunks_across_all_four_policies(tmp_path: Path) -> None:
    docs_dir = tmp_path / "policy_docs"
    docs_dir.mkdir()
    source_dir = Path(__file__).resolve().parents[3] / "data" / "policy_docs"
    for src in source_dir.glob("*.md"):
        (docs_dir / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    chunks = ingest_policy_docs(_settings(docs_dir))
    docs = {c["doc"] for c in chunks}
    sections = {(c["doc"], c["section"]) for c in chunks}

    assert docs == {
        "password-reset-sop.md",
        "security-guidelines.md",
        "software-request-sop.md",
        "vpn-access-policy.md",
    }
    # Representative sections from each policy.
    assert ("vpn-access-policy.md", "5.1") in sections
    assert ("software-request-sop.md", "4.1") in sections
    assert ("password-reset-sop.md", "4.2") in sections
    assert ("security-guidelines.md", "2.2") in sections

    for chunk in chunks:
        assert chunk["doc"]
        assert chunk["section"].count(".") == 1
        assert chunk["title"]
        assert chunk["snippet"]
        assert chunk["content_hash"]
        assert "§" not in chunk["snippet"]
        assert "§" not in format_citation(chunk["doc"], chunk["section"])


def test_citation_format_is_section_xy_never_section_symbol(tmp_path: Path) -> None:
    docs_dir = tmp_path / "policy_docs"
    docs_dir.mkdir()
    _write_policy(
        docs_dir / "vpn-access-policy.md",
        "VPN Policy",
        "## Section 5.1 Troubleshooting\n\nUse the corporate VPN for remote access.\n",
    )
    chunks = ingest_policy_docs(_settings(docs_dir))
    assert chunks
    citation = format_citation(chunks[0]["doc"], chunks[0]["section"])
    assert citation == "vpn-access-policy.md, Section 5.1"
    assert "§" not in citation


def test_idempotent_resync_skips_unchanged_hashes(tmp_path: Path) -> None:
    docs_dir = tmp_path / "policy_docs"
    docs_dir.mkdir()
    _write_policy(
        docs_dir / "vpn-access-policy.md",
        "VPN Policy",
        "## Section 1.1 Purpose\n\nVPN is required for remote access.\n",
    )
    settings = _settings(docs_dir)

    first = ingest_policy_docs(settings)
    second = ingest_policy_docs(settings)

    assert [c["content_hash"] for c in first] == [c["content_hash"] for c in second]
    assert len(first) == len(second) == 1

    # Change content: hash and chunk content must change.
    _write_policy(
        docs_dir / "vpn-access-policy.md",
        "VPN Policy",
        "## Section 1.1 Purpose\n\nVPN is required for all remote access to internal systems.\n",
    )
    third = ingest_policy_docs(settings)
    assert len(third) == 1
    assert third[0]["content_hash"] != first[0]["content_hash"]


def test_retrieval_returns_relevant_sections_for_known_queries(tmp_path: Path) -> None:
    source_dir = Path(__file__).resolve().parents[3] / "data" / "policy_docs"
    docs_dir = tmp_path / "policy_docs"
    docs_dir.mkdir()
    for src in source_dir.glob("*.md"):
        (docs_dir / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    settings = _settings(docs_dir)
    ingest_policy_docs(settings)

    vpn = retrieve_policy_chunks("VPN troubleshooting cannot connect", settings)
    assert vpn
    assert any(r["doc"] == "vpn-access-policy.md" and r["section"] == "5.1" for r in vpn)
    assert all("§" not in format_citation(r["doc"], r["section"]) for r in vpn)

    vpn_access = retrieve_policy_chunks("How do I request VPN access approval?", settings)
    assert any(r["doc"] == "vpn-access-policy.md" for r in vpn_access)

    software = retrieve_policy_chunks("I need Figma license software request", settings)
    assert any(r["doc"] == "software-request-sop.md" for r in software)

    password = retrieve_policy_chunks("I forgot my password and MFA reset", settings)
    assert any(r["doc"] == "password-reset-sop.md" for r in password)

    security = retrieve_policy_chunks("How to handle a leaked API key incident?", settings)
    assert any(r["doc"] == "security-guidelines.md" for r in security)


def test_out_of_scope_queries_refuse_cleanly(tmp_path: Path) -> None:
    source_dir = Path(__file__).resolve().parents[3] / "data" / "policy_docs"
    docs_dir = tmp_path / "policy_docs"
    docs_dir.mkdir()
    for src in source_dir.glob("*.md"):
        (docs_dir / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    settings = _settings(docs_dir)

    for query in ("What was Q4 net profit?", "CEO salary", "parental leave policy"):
        results = retrieve_policy_chunks(query, settings)
        assert results == []
        with pytest.raises(RetrievalError) as exc:
            retrieve_policy_chunks(query, settings, require_match=True)
        msg = str(exc.value)
        assert "don't have enough policy evidence" in msg.lower() or "out of scope" in msg.lower()


def test_oversized_section_subsplit_keeps_same_section_metadata(tmp_path: Path) -> None:
    docs_dir = tmp_path / "policy_docs"
    docs_dir.mkdir()
    para = "VPN remote access troubleshooting step. " * 20
    body = "## Section 5.1 Troubleshooting\n\n" + ("\n\n".join([para, para, para, para]))
    _write_policy(docs_dir / "vpn-access-policy.md", "VPN Policy", body)
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        OFFLINE_MODE=True,
        POLICY_DOCS_DIR=str(docs_dir),
        RAG_TOP_K=4,
        RAG_MIN_SCORE=0.0,
        RAG_CHUNK_MAX_CHARS=220,
    )

    chunks = parse_policy_markdown(docs_dir / "vpn-access-policy.md", settings)

    assert len(chunks) > 1
    assert {c.section for c in chunks} == {"5.1"}
    assert {c.title for c in chunks} == {"Troubleshooting"}
    assert all(len(c.text) <= 220 for c in chunks)
    assert all(c.doc == "vpn-access-policy.md" for c in chunks)


def test_offline_fallback_is_deterministic_without_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs_dir = tmp_path / "policy_docs"
    docs_dir.mkdir()
    _write_policy(
        docs_dir / "vpn-access-policy.md",
        "VPN Policy",
        "## Section 5.1 VPN Troubleshooting\n\nUse WireGuard and VPN MFA before remote access.\n\n"
        "## Section 1.1 Purpose\n\nDefines VPN scope.\n",
    )
    settings = _settings(docs_dir)
    ingest_policy_docs(settings)

    # Guard against accidental embedding/network path in offline mode.
    def _boom(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("network/embedding path must not run in offline mode")

    monkeypatch.setattr("app.ai.rag.retriever._embed_query", _boom)

    first = retrieve_policy_chunks("vpn troubleshooting", settings)
    second = retrieve_policy_chunks("vpn troubleshooting", settings)
    assert first == second
    assert first[0]["section"] == "5.1"


def test_chroma_cosine_similarity_rejects_orthogonal_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys
    import types

    docs_dir = tmp_path / "policy_docs"
    docs_dir.mkdir()
    _write_policy(
        docs_dir / "vpn-access-policy.md",
        "VPN Policy",
        "## Section 1.1 Purpose\n\nDefines VPN scope.\n",
    )

    class FakeCollection:
        def count(self) -> int:
            return 4

        def query(self, **_kwargs):  # type: ignore[no-untyped-def]
            return {
                "metadatas": [
                    [
                        {"doc": "vpn-access-policy.md", "section": "2.1", "snippet": "exact"},
                        {"doc": "vpn-access-policy.md", "section": "2.2", "snippet": "close"},
                        {
                            "doc": "security-guidelines.md",
                            "section": "1.1",
                            "snippet": "orthogonal",
                        },
                        {"doc": "password-reset-sop.md", "section": "1.2", "snippet": "opposite"},
                    ]
                ],
                "distances": [[0.0, 0.25, 1.0, 1.5]],
                "documents": [["exact", "close", "orthogonal", "opposite"]],
            }

    class FakeClient:
        def __init__(self, path: str) -> None:
            self.path = path

        def get_or_create_collection(self, **_kwargs):  # type: ignore[no-untyped-def]
            return FakeCollection()

    fake_chroma = types.ModuleType("chromadb")
    fake_chroma.PersistentClient = FakeClient  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "chromadb", fake_chroma)
    monkeypatch.setattr("app.ai.rag.retriever._embed_query", lambda _q, _s: [0.1, 0.2])

    settings = Settings(
        _env_file=None,
        APP_ENV="development",
        OFFLINE_MODE=False,
        GEMINI_API_KEY="unit-test-key",
        POLICY_DOCS_DIR=str(docs_dir),
        CHROMA_DIR=str(tmp_path / "chroma"),
    )
    hits = retrieve_policy_chunks("How do I install VPN?", settings)
    assert [h["section"] for h in hits] == ["2.1", "2.2"]
    assert hits[0]["score"] == 1.0
    assert hits[1]["score"] == 0.75
