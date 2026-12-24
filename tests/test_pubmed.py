from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
import requests

from papis.testing import make_fake_response

if TYPE_CHECKING:
    from papis.testing import TemporaryConfiguration


@pytest.mark.xfail(reason="remote pmid validity check can timeout")
def test_match(tmp_config: TemporaryConfiguration) -> None:
    from papis.importer.pubmed import PubMedImporter

    assert PubMedImporter.match("28012456")
    assert PubMedImporter.match("5503630")
    assert PubMedImporter.match("   1397  ")
    assert PubMedImporter.match("ABC1") is None
    assert PubMedImporter.match("1ABC") is None


def test_get_data_missing_pmid(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty PubMed response for an unknown PMID returns {}."""
    import papis.pubmed

    monkeypatch.setattr(requests.Session, "get", make_fake_response(200, b"[]"))

    assert papis.pubmed.get_data("99999999") == {}


def test_get_data_valid(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A valid PubMed JSON response is converted to document data."""
    import papis.pubmed

    content = json.dumps({
        "title": "Some title",
        "author": [{"family": "Knuth", "given": "Donald E."}],
    }).encode()
    monkeypatch.setattr(requests.Session, "get", make_fake_response(200, content))

    data = papis.pubmed.get_data("99999999")
    assert data["title"] == "Some title"
    assert data["author"] == "Knuth, Donald E."


@pytest.mark.parametrize("status_code", [400, 404, 500])
def test_get_data_http_error(
    tmp_config: TemporaryConfiguration,
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    """Any non-OK status raises a source query error."""
    import papis.pubmed
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(requests.Session, "get", make_fake_response(status_code))

    with pytest.raises(SourceQueryError, match="Could not query PubMed"):
        papis.pubmed.get_data("99999999")


def test_get_data_request_error(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A PubMed transport failure raises a source query error."""
    import papis.pubmed
    from papis.exceptions import SourceQueryError

    def get(self: Any, url: str, **kwargs: Any) -> Any:
        raise requests.ConnectionError("no route to host")

    monkeypatch.setattr(requests.Session, "get", get)

    with pytest.raises(SourceQueryError, match="Could not query PubMed"):
        papis.pubmed.get_data("99999999")


@pytest.mark.parametrize("content", [b"<html>", b"\xff", b'"a string"'])
def test_get_data_invalid_response(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, content: bytes
) -> None:
    """Malformed PubMed responses raise source query errors."""
    import papis.pubmed
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(requests.Session, "get", make_fake_response(200, content))

    with pytest.raises(SourceQueryError, match="Unexpected response from PubMed"):
        papis.pubmed.get_data("99999999")
