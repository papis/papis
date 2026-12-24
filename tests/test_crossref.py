from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock

import pytest
import requests
from habanero.exceptions import RequestError

if TYPE_CHECKING:
    from papis.testing import TemporaryConfiguration

RESOURCEDIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "resources", "crossref"
)


def _get_test_json(filename: str) -> dict[str, Any]:
    with open(filename, encoding="utf-8") as fd:
        result = json.load(fd)

    assert isinstance(result, dict)
    return result


@pytest.mark.xfail(reason="crossref times out quite often")
def test_get_data(tmp_config: TemporaryConfiguration) -> None:
    from papis.crossref import get_data

    data = get_data(
        author="Albert Einstein",
        max_results=1,
    )
    assert data
    assert len(data) == 1


@pytest.mark.parametrize(
    ("doi", "basename"),
    [
        ("10.1103/physrevb.89.140501", "test_1_multiple_authors"),
        ("10.1103/physrevb.89.140501", "test_2_abstract"),
        ("10.1145/3184558.3186235", "test_3_conference"),
        ("10.1007/978-3-0348-8720-5_13", "test_4_multiple_isbn"),
        ("10.1103/PhysRevA.106.022212", "test_5_aps_article_number"),
    ],
)
def test_doi_to_data(
    tmp_config: TemporaryConfiguration,
    monkeypatch: pytest.MonkeyPatch,
    doi: str,
    basename: str,
) -> None:
    infile = os.path.join(RESOURCEDIR, f"{basename}.json")
    outfile = os.path.join(RESOURCEDIR, f"{basename}_out.json")

    import papis.crossref

    # data = papis.crossref._get_crossref_works(ids=[doi])
    # with open(infile, "w", encoding="utf-8") as f:
    #     json.dump(data, f, sort_keys=True, indent=2)

    monkeypatch.setattr(
        papis.crossref, "_get_crossref_works", lambda **x: _get_test_json(infile)
    )

    data = papis.crossref.doi_to_data(doi)
    # with open(outfile, "w", encoding="utf-8") as f:
    #     json.dump(data, f, sort_keys=True, indent=2)

    result = _get_test_json(outfile)

    assert data == result


_not_found_response = requests.Response()
_not_found_response.status_code = 404

_NOT_FOUND_ERRORS = [
    RequestError(404, "missing"),
    RequestError(410, "gone"),
    requests.HTTPError("404 Not Found", response=_not_found_response),
]


@pytest.mark.parametrize("exc", _NOT_FOUND_ERRORS)
def test_get_data_not_found(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    """404/410 responses to a DOI lookup are treated as absent."""
    import papis.crossref

    monkeypatch.setattr(papis.crossref, "_get_crossref_works", Mock(side_effect=exc))

    assert papis.crossref.get_data(dois=["10.0000/not-found"]) == []


@pytest.mark.parametrize("exc", _NOT_FOUND_ERRORS)
def test_get_data_query_http_error(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    """A 404/410 to a search query is an error."""
    import papis.crossref
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(papis.crossref, "_get_crossref_works", Mock(side_effect=exc))

    with pytest.raises(SourceQueryError, match="Could not query Crossref"):
        papis.crossref.get_data(query="not-found")


@pytest.mark.parametrize(
    "exc",
    [
        RequestError(500, "server error"),
        RuntimeError("connection reset"),
    ],
)
def test_get_data_error(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    """Unexpected Crossref errors become source query errors."""
    import papis.crossref
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(papis.crossref, "_get_crossref_works", Mock(side_effect=exc))

    with pytest.raises(SourceQueryError, match="Could not query Crossref"):
        papis.crossref.get_data(dois=["10.0000/foo"])


@pytest.mark.parametrize("results", [{"no-message": None}, 42, None])
def test_get_data_invalid_response(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, results: Any
) -> None:
    """Malformed Crossref works responses become source query errors."""
    import papis.crossref
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(papis.crossref, "_get_crossref_works", lambda **kwargs: results)

    with pytest.raises(SourceQueryError, match="Could not query Crossref"):
        papis.crossref.get_data(dois=["10.0000/foo"])
