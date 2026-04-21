from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

import papis.config
from papis.sources.handler import FileReference, Followup
from papis.testing import make_lookup_handler, make_parse_handler, make_search_handler

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi.testclient import TestClient

    from papis.testing import TemporaryConfiguration


# =============================================================================
# GET /libraries/{library}/sources
# =============================================================================


def test_list_sources(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """GET /sources lists the installed source handlers."""
    response = client.get("/api/v1/libraries/test/sources")
    assert response.status_code == 200

    sources = response.json()["sources"]
    names = [source["name"] for source in sources]
    assert names == sorted(names)
    assert {"arxiv", "doi", "fallback"} <= set(names)
    # client-only handlers never run on the server
    assert "folder" not in names
    assert "lib" not in names


def test_list_sources_reports_capabilities(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """GET /sources reports capabilities and search fields of each handler."""
    handler_registry(
        make_lookup_handler("looker"),
        make_search_handler("searcher", search_fields=("author", "title")),
    )

    response = client.get("/api/v1/libraries/test/sources")
    assert response.status_code == 200

    sources = {source["name"]: source for source in response.json()["sources"]}
    assert sources["looker"]["capabilities"] == ["lookup"]
    assert sources["looker"]["search_fields"] == []
    assert sources["searcher"]["capabilities"] == ["lookup", "search"]
    assert sources["searcher"]["search_fields"] == ["author", "title"]


def test_list_sources_unknown_library(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET /sources returns 404 for an unknown library."""
    response = client.get("/api/v1/libraries/nope/sources")
    assert response.status_code == 404
    assert response.json()["type"] == "/errors/library-not-found"


# =============================================================================
# POST /libraries/{library}/sources/lookup
# =============================================================================


def test_lookup_returns_document_and_files(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup returns metadata, files and messages per handler."""
    handler_registry(
        make_lookup_handler(
            "fake",
            priority=6,
            document={"title": "Test Paper", "year": 2024},
            files=[FileReference(url="https://example.com/paper.pdf", extension="pdf")],
            message="partial data",
        )
    )

    response = client.post(
        "/api/v1/libraries/test/sources/lookup", json={"input": "10.1234/test"}
    )
    assert response.status_code == 200

    (result,) = response.json()["results"]
    assert result["source"] == "fake"
    assert result["priority"] == 6
    assert result["status"] == "ok"
    assert result["message"] == "partial data"
    assert result["metadata"] == {"title": "Test Paper", "year": 2024}
    (file,) = result["file_references"]
    assert file["url"] == "https://example.com/paper.pdf"
    assert file["extension"] == "pdf"
    assert file["path"] is None


def test_lookup_reports_statuses_per_source(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup reports each handler's status instead of failing."""
    handler_registry(
        make_lookup_handler("winner", priority=9, document={"title": "OK"}),
        make_lookup_handler("nomatch", match_result=False),
        make_lookup_handler("badmatch", match_exc=RuntimeError("boom")),
        make_lookup_handler("empty", returns_none=True),
        make_lookup_handler("broken", lookup_exc=RuntimeError("boom")),
    )

    response = client.post(
        "/api/v1/libraries/test/sources/lookup", json={"input": "10.1234/test"}
    )
    assert response.status_code == 200

    results = {result["source"]: result for result in response.json()["results"]}
    assert results["winner"]["status"] == "ok"
    assert results["nomatch"]["status"] == "no_match"
    assert results["badmatch"]["status"] == "match_failed"
    assert "boom" in results["badmatch"]["message"]
    assert results["empty"]["status"] == "failed"
    assert results["broken"]["status"] == "failed"
    assert "boom" in results["broken"]["message"]


def test_lookup_orders_by_priority(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup returns results in merge order (ascending priority)."""
    handler_registry(
        make_lookup_handler("high", priority=9, document={"title": "high"}),
        make_lookup_handler("low", priority=1, document={"title": "low"}),
        make_lookup_handler("mid", priority=5, document={"title": "mid"}),
    )

    response = client.post(
        "/api/v1/libraries/test/sources/lookup", json={"input": "10.1234/test"}
    )
    assert response.status_code == 200
    assert [result["source"] for result in response.json()["results"]] == [
        "low",
        "mid",
        "high",
    ]


def test_lookup_restricts_to_requested_sources(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup only runs the requested handlers."""
    handler_registry(
        make_lookup_handler("first", document={"title": "first"}),
        make_lookup_handler("second", document={"title": "second"}),
    )

    response = client.post(
        "/api/v1/libraries/test/sources/lookup",
        json={"input": "10.1234/test", "sources": ["second"]},
    )
    assert response.status_code == 200
    assert [result["source"] for result in response.json()["results"]] == ["second"]


def test_lookup_emits_followup(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup emits followup requests instead of resolving them."""
    handler_registry(
        make_lookup_handler(
            "web",
            priority=5,
            document={"title": "From page"},
            followup=Followup(
                url="https://example.com/cite.bib", format="bibtex", priority=6
            ),
        ),
        make_lookup_handler("bibtex", priority=5, document={"title": "From BibTeX"}),
    )

    with patch("papis.gather.fetch_metadata_content") as mock_fetch:
        response = client.post(
            "/api/v1/libraries/test/sources/lookup",
            # NOTE: the followup's 'format' names the handler for the resubmission
            json={"input": "https://x.test", "sources": ["web"]},
        )

    assert response.status_code == 200
    # the server never downloads: resolution is the client's job
    mock_fetch.assert_not_called()

    (result,) = response.json()["results"]
    assert result["status"] == "ok"
    # the result is the origin's; the followup passes through unresolved
    assert result["metadata"] == {"title": "From page"}
    assert result["followup"] == {
        "url": "https://example.com/cite.bib",
        "format": "bibtex",
        "priority": 6,
    }


def test_lookup_hides_file_paths_when_not_local(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup only exposes local file paths in local mode."""
    papis.config.set("server-local-mode", False)
    handler_registry(
        make_lookup_handler("folder", files=[FileReference(path="/tmp/doc/paper.pdf")])
    )

    response = client.post(
        "/api/v1/libraries/test/sources/lookup", json={"input": "/tmp/doc"}
    )
    assert response.status_code == 200
    (file,) = response.json()["results"][0]["file_references"]
    assert file["path"] is None


def test_lookup_exposes_file_paths_in_local_mode(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup exposes local file paths in local mode."""
    papis.config.set("server-local-mode", True)
    handler_registry(
        make_lookup_handler("folder", files=[FileReference(path="/tmp/doc/paper.pdf")])
    )

    response = client.post(
        "/api/v1/libraries/test/sources/lookup", json={"input": "/tmp/doc"}
    )
    assert response.status_code == 200
    (file,) = response.json()["results"][0]["file_references"]
    assert file["path"] == "/tmp/doc/paper.pdf"


def test_lookup_unknown_source_returns_404(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup returns 404 for unknown handler names."""
    handler_registry(make_lookup_handler("doi"))

    response = client.post(
        "/api/v1/libraries/test/sources/lookup",
        json={"input": "10.1234/test", "sources": ["doi", "nope"]},
    )
    assert response.status_code == 404

    body = response.json()
    assert body["type"] == "/errors/source-not-found"
    assert body["context"]["sources"] == ["nope"]


def test_lookup_without_evidence_returns_400(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST /sources/lookup returns 400 when there is nothing to look up."""
    response = client.post("/api/v1/libraries/test/sources/lookup", json={})
    assert response.status_code == 400
    assert response.json()["type"] == "/errors/empty-request"


def test_lookup_empty_sources_runs_no_handlers(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/lookup with an empty source list runs nothing."""
    handler_registry(
        make_lookup_handler("first", document={"title": "first"}),
        make_lookup_handler("second", document={"title": "second"}),
    )

    response = client.post(
        "/api/v1/libraries/test/sources/lookup",
        json={"input": "10.1234/test", "sources": []},
    )
    assert response.status_code == 200
    assert response.json()["results"] == []


# =============================================================================
# POST /libraries/{library}/sources/search
# =============================================================================


def test_search_returns_documents(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/search returns the documents of each handler."""
    handler_registry(
        make_search_handler(
            "fake", documents=[{"title": "A", "ref": "entry-key"}, {"title": "B"}]
        )
    )

    response = client.post(
        "/api/v1/libraries/test/sources/search", json={"query": "relativity"}
    )
    assert response.status_code == 200

    (result,) = response.json()["results"]
    assert result["source"] == "fake"
    assert result["status"] == "ok"
    assert result["documents"] == [
        {"title": "A", "ref": "entry-key"},
        {"title": "B"},
    ]


def test_search_rejects_unsupported_filters(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/search reports no_match for filters a handler cannot use."""
    handler_registry(make_search_handler("fake", search_fields=("author", "title")))

    response = client.post(
        "/api/v1/libraries/test/sources/search",
        json={"query": "relativity", "filters": {"year": ["1905"]}},
    )
    assert response.status_code == 200

    (result,) = response.json()["results"]
    assert result["status"] == "no_match"
    assert "year" in result["message"]


def test_search_passes_max_results(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/search forwards max_results to the handlers."""
    calls: list[int] = []
    handler_registry(
        make_search_handler(
            "fake", on_search=lambda query, max_results: calls.append(max_results)
        )
    )

    response = client.post(
        "/api/v1/libraries/test/sources/search",
        json={"query": "relativity", "max_results": 7},
    )
    assert response.status_code == 200
    assert calls == [7]


def test_search_without_query_returns_400(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST /sources/search returns 400 without a query or filters."""
    response = client.post("/api/v1/libraries/test/sources/search", json={})
    assert response.status_code == 400
    assert response.json()["type"] == "/errors/empty-request"


def test_search_failure_reports_status(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/search reports failing handlers instead of failing."""
    handler_registry(
        make_search_handler("working", documents=[{"title": "A"}]),
        make_search_handler("broken", search_exc=RuntimeError("boom")),
        make_search_handler("empty", returns_none=True),
    )

    response = client.post(
        "/api/v1/libraries/test/sources/search", json={"query": "relativity"}
    )
    assert response.status_code == 200

    results = {result["source"]: result for result in response.json()["results"]}
    assert results["working"]["status"] == "ok"
    assert results["broken"]["status"] == "failed"
    assert "boom" in results["broken"]["message"]
    assert results["empty"]["status"] == "failed"


# =============================================================================
# POST /libraries/{library}/sources/parse
# =============================================================================


def test_parse_returns_documents(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/parse returns the parsed documents."""
    handler_registry(
        make_parse_handler("bibtex", documents=[{"title": "A"}, {"title": "B"}])
    )

    response = client.post(
        "/api/v1/libraries/test/sources/parse",
        json={"content": "@article{a, title={A}}", "sources": ["bibtex"]},
    )
    assert response.status_code == 200

    (result,) = response.json()["results"]
    assert result["source"] == "bibtex"
    assert result["status"] == "ok"
    assert result["documents"] == [{"title": "A"}, {"title": "B"}]


def test_parse_reports_handlers_without_capability(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/parse reports no_match for handlers that cannot parse."""
    handler_registry(make_lookup_handler("fake"))

    response = client.post(
        "/api/v1/libraries/test/sources/parse",
        json={"content": "x", "sources": ["fake"]},
    )
    assert response.status_code == 200

    (result,) = response.json()["results"]
    assert result["status"] == "no_match"
    assert "parse" in result["message"]


def test_parse_without_content_returns_400(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST /sources/parse returns 400 when there is no content to parse."""
    response = client.post("/api/v1/libraries/test/sources/parse", json={})
    assert response.status_code == 400
    assert response.json()["type"] == "/errors/empty-request"


def test_parse_reports_failure_status(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    handler_registry: Callable[..., None],
) -> None:
    """POST /sources/parse reports failing and declining handlers per result."""
    handler_registry(
        make_parse_handler("working", documents=[{"title": "A"}]),
        make_parse_handler("broken", parse_exc=RuntimeError("boom")),
        make_parse_handler("declining", returns_none=True),
    )

    response = client.post(
        "/api/v1/libraries/test/sources/parse", json={"content": "@article{a}"}
    )
    assert response.status_code == 200

    results = {result["source"]: result for result in response.json()["results"]}
    assert results["working"]["status"] == "ok"
    assert results["broken"]["status"] == "failed"
    assert "boom" in results["broken"]["message"]
    assert results["declining"]["status"] == "no_match"
