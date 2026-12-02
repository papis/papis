"""Unit tests for the low-level HTTP client internals."""

from __future__ import annotations

import json
from typing import Any

import httpx2
import pytest
from pydantic import ValidationError

from papis.client import (
    Client,
    PapisApiError,
    PapisClientError,
    _check_response,  # ruff:ignore[import-private-name]
    _etag_version,  # ruff:ignore[import-private-name]
)
from papis.strings import FormatPattern

# =============================================================================
# _check_response
# =============================================================================


def test_check_response_success_passes_through() -> None:
    """2xx responses are returned unchanged."""
    response = httpx2.Response(200, json={"ok": True})
    assert _check_response(response) is response


def test_check_response_304_is_success() -> None:
    """304 Not Modified is treated as success."""
    response = httpx2.Response(304)
    assert _check_response(response) is response


def test_check_response_parses_rfc7807_error() -> None:
    """A JSON error body with ``type`` raises PapisApiError with all fields."""
    body = {
        "type": "/errors/folder-exists",
        "title": "Conflict",
        "status": 409,
        "detail": "Folder already exists",
        "context": {"folder": "some-path"},
    }
    response = httpx2.Response(409, json=body)

    try:
        _check_response(response)
    except PapisApiError as exc:
        assert exc.type == "/errors/folder-exists"
        assert exc.detail == "Folder already exists"
        assert exc.context == {"folder": "some-path"}
        assert exc.status_code == 409
    else:
        raise AssertionError("Expected PapisApiError")


def test_check_response_falls_back_on_non_dict_json() -> None:
    """Non-dict JSON body falls through to generic error."""
    response = httpx2.Response(500, json=[1, 2, 3])

    try:
        _check_response(response)
    except PapisApiError as exc:
        assert exc.status_code == 500
        assert exc.type is None
    else:
        raise AssertionError("Expected PapisApiError")


def test_check_response_falls_back_on_non_json_body() -> None:
    """A non-JSON body raises PapisApiError with the body text as detail."""
    response = httpx2.Response(502, content=b"Bad Gateway")

    try:
        _check_response(response)
    except PapisApiError as exc:
        assert exc.status_code == 502
        assert exc.detail == "Bad Gateway"
    else:
        raise AssertionError("Expected PapisApiError")


@pytest.mark.parametrize(
    "override",
    [
        {"detail": None},
        {"title": None},
        {"type": 42},
        {"status": "not-a-number"},
        {"context": "not-a-dict"},
    ],
)
def test_check_response_rejects_malformed_problem_detail(
    override: dict[str, Any],
) -> None:
    """A body with a ``type`` is a problem detail and must match the model."""
    body = {
        "type": "/errors/bad-request",
        "title": "Bad request",
        "status": 400,
        "detail": "bad request",
        **override,
    }
    response = httpx2.Response(400, json=body)

    # a server bug: whatever pydantic raises must not become a PapisClientError
    with pytest.raises(ValidationError):
        _check_response(response)


# =============================================================================
# _etag_version


def test_etag_version_parses_quoted_integer() -> None:
    """A quoted integer ETag gives the version."""
    response = httpx2.Response(200, headers={"etag": '"42"'})
    assert _etag_version(response) == 42


@pytest.mark.parametrize("etag", [None, '"not-a-number"'])
def test_etag_version_raises_on_invalid_header(etag: str | None) -> None:
    """A missing or non-numeric ETag is a server bug, not an API error."""
    headers = {} if etag is None else {"etag": etag}
    response = httpx2.Response(200, headers=headers)

    with pytest.raises(ValueError):
        _etag_version(response)


# =============================================================================
# Client._request


@pytest.mark.parametrize(
    ("name", "encoded"),
    [
        ("hash#1.pdf", "hash%231.pdf"),
        ("50%.pdf", "50%25.pdf"),
        ("a b.pdf", "a%20b.pdf"),
    ],
)
def test_request_quotes_path_segments(name: str, encoded: str) -> None:
    """A name with reserved characters stays one path segment."""
    seen: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.raw_path.decode())
        return httpx2.Response(200, content=b"data")

    client = Client(transport=httpx2.MockTransport(handler))

    client.get_file("lib", "doc-1", name)

    assert seen == [f"/api/v1/libraries/lib/documents/doc-1/files/{encoded}"]


def test_request_transport_error_becomes_client_error() -> None:
    """An unreachable server is a PapisClientError, not a PapisApiError."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("Connection refused", request=request)

    client = Client(transport=httpx2.MockTransport(handler))

    with pytest.raises(PapisClientError) as exc_info:
        client.get_health()

    assert not isinstance(exc_info.value, PapisApiError)
    assert "Request to the server failed" in str(exc_info.value)


# =============================================================================
# request bodies (JSON Merge Patch: absent = leave, null = default, value = set)


def test_modify_document_folder_tri_state_on_the_wire() -> None:
    """An omitted folder is absent from the body, *None* is sent as JSON null."""
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(
            200,
            json={"metadata": {"papis_id": "p"}, "folder": "f"},
            headers={"etag": '"1"'},
        )

    client = Client(transport=httpx2.MockTransport(handler))

    client.modify_document("lib", "doc-1", data={"title": "T"})
    client.modify_document("lib", "doc-1", folder=None)
    client.modify_document("lib", "doc-1", folder="papers/x")
    client.modify_document(
        "lib", "doc-1", folder=FormatPattern("jinja2", "{{ doc.year }}")
    )
    client.modify_document("lib", "doc-1", folder=FormatPattern(None, "papers/y"))

    assert bodies == [
        {"metadata": {"title": "T"}},
        {"folder": None},
        {"folder": "papers/x", "folder_formatter": "python"},
        {"folder": "{{ doc.year }}", "folder_formatter": "jinja2"},
        {"folder": "papers/y", "folder_formatter": "python"},
    ]


def test_empty_pattern_is_not_sent() -> None:
    """An empty pattern means "use the configured default", so it is omitted."""
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(
            200,
            json={"metadata": {"papis_id": "p"}, "folder": "f"},
            headers={"etag": '"1"'},
        )

    client = Client(transport=httpx2.MockTransport(handler))

    client.modify_document("lib", "doc-1", folder=FormatPattern("python", ""))

    assert bodies == [{"folder": None}]


def test_rename_sends_null_filename_to_use_the_default() -> None:
    """An omitted new filename is sent as JSON null (the server-side default)."""
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json={"name": "x"})

    client = Client(transport=httpx2.MockTransport(handler))

    client.rename_file("lib", "doc-1", "old.pdf")
    client.rename_notes("lib", "doc-1")

    assert bodies == [{"filename": None}, {"filename": None}]


# =============================================================================
# Client.get_notes


def test_get_notes_only_swallows_notes_not_found() -> None:
    """``notes-not-found`` yields *None*, but a missing document raises."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/doc-1/notes"):
            return httpx2.Response(
                404,
                json={
                    "type": "/errors/notes-not-found",
                    "title": "Not found",
                    "status": 404,
                    "detail": "Document 'doc-1' has no notes",
                },
            )
        return httpx2.Response(
            404,
            json={
                "type": "/errors/document-not-found",
                "title": "Not found",
                "status": 404,
                "detail": "Document 'missing' not found",
            },
        )

    client = Client(transport=httpx2.MockTransport(handler))

    assert client.get_notes("lib", "doc-1") is None

    with pytest.raises(PapisApiError) as exc_info:
        client.get_notes("lib", "missing")

    assert exc_info.value.type == "/errors/document-not-found"
