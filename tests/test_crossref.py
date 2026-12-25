from __future__ import annotations

import json
import os
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from papis.testing import ResourceCache, TemporaryConfiguration

RESOURCEDIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "resources", "crossref"
)


def _get_test_json(filename: str) -> dict[str, Any]:
    with open(filename, encoding="utf-8") as fd:
        result = json.load(fd)

    assert isinstance(result, dict)
    return result


@pytest.mark.xfail(reason="online service is flaky")
def test_get_data_online(tmp_config: TemporaryConfiguration) -> None:
    """Checks that data can be fetched from the online crossref service."""
    from papis.crossref import get_data

    data = get_data(
        author="Albert Einstein",
        max_results=1,
    )
    assert data
    assert len(data) == 1


@pytest.mark.resource_setup(cachedir="resources/crossref")
def test_get_data(
    tmp_config: TemporaryConfiguration,
    monkeypatch: pytest.MonkeyPatch,
    resource_cache: ResourceCache,
) -> None:
    """Checks that crossref data is processed correctly."""
    infile = os.path.join(RESOURCEDIR, "test_1_multiple_authors.json")

    import papis.crossref

    calls: dict[str, Any] = {}

    def _get_works(**kwargs: Any) -> Any:
        calls.update(kwargs)
        return _get_test_json(infile)

    monkeypatch.setattr(papis.crossref, "_get_crossref_works", _get_works)

    data = papis.crossref.get_data(author="Albert Einstein", max_results=1)
    expected = resource_cache.get_local_resource("get_data_out.json", data)

    assert data == expected
    assert calls["query_author"] == "Albert Einstein"
    assert calls["limit"] == 1
    assert calls["sort"] == "score"
    assert calls["order"] == "desc"
    assert calls["filter"] == {}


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
@pytest.mark.resource_setup(cachedir="resources/crossref")
def test_doi_to_data(
    tmp_config: TemporaryConfiguration,
    monkeypatch: pytest.MonkeyPatch,
    resource_cache: ResourceCache,
    doi: str,
    basename: str,
) -> None:
    infile = os.path.join(RESOURCEDIR, f"{basename}.json")

    import papis.crossref

    monkeypatch.setattr(
        papis.crossref, "_get_crossref_works", lambda **x: _get_test_json(infile)
    )

    data = papis.crossref.doi_to_data(doi)
    expected = resource_cache.get_local_resource(f"{basename}_out.json", data)

    assert data == expected


class _NotFoundError(Exception):
    status_code = 404


class _NotFoundWithResponseError(Exception):
    def __init__(self) -> None:
        super().__init__("404 Not Found")
        self.response = SimpleNamespace(status_code=404)


class _GoneError(Exception):
    status_code = 410


class _ServerError(Exception):
    status_code = 500


def _raise(exc: Exception) -> Any:
    raise exc


@pytest.mark.parametrize(
    "exc",
    [
        _NotFoundError("missing"),
        _NotFoundWithResponseError(),
        _GoneError("gone"),
    ],
)
def test_get_data_not_found(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    import papis.crossref

    monkeypatch.setattr(
        papis.crossref, "_get_crossref_works", lambda **kwargs: _raise(exc)
    )

    assert papis.crossref.get_data(dois=["10.0000/not-found"]) == []


@pytest.mark.parametrize(
    "exc",
    [
        _NotFoundError("missing"),
        _NotFoundWithResponseError(),
        _GoneError("gone"),
    ],
)
def test_get_data_query_not_found(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    import papis.crossref
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(
        papis.crossref, "_get_crossref_works", lambda **kwargs: _raise(exc)
    )

    with pytest.raises(SourceQueryError, match="Could not query Crossref"):
        papis.crossref.get_data(query="not-found")


@pytest.mark.parametrize(
    "exc",
    [
        _ServerError("server error"),
        RuntimeError("connection reset"),
    ],
)
def test_get_data_error(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    import papis.crossref
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(
        papis.crossref, "_get_crossref_works", lambda **kwargs: _raise(exc)
    )

    with pytest.raises(SourceQueryError, match="Could not query Crossref"):
        papis.crossref.get_data(dois=["10.0000/foo"])


@pytest.mark.parametrize("results", [{"no-message": None}, 42])
def test_get_data_invalid_response(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, results: Any
) -> None:
    import papis.crossref
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(papis.crossref, "_get_crossref_works", lambda **kwargs: results)

    with pytest.raises(SourceQueryError, match="Could not query Crossref"):
        papis.crossref.get_data(dois=["10.0000/foo"])


def test_bibtex_to_crossref_types() -> None:
    """Every mapped type is a valid Crossref type that converts back to the
    same BibTeX type (aliases included)."""
    from papis.bibtex import bibtex_type_aliases
    from papis.crossref import (
        BIBTEX_TO_CROSSREF_CONVERTER,
        CROSSREF_TO_BIBTEX_CONVERTER,
        CROSSREF_TYPES,
    )

    for bibtex_type, crossref_type in BIBTEX_TO_CROSSREF_CONVERTER.items():
        assert crossref_type in CROSSREF_TYPES

        converted = CROSSREF_TO_BIBTEX_CONVERTER[crossref_type]
        expected = bibtex_type_aliases.get(bibtex_type, bibtex_type)
        assert converted == expected, (
            f"'{bibtex_type}' -> '{crossref_type}' -> '{converted}'"
        )


@pytest.mark.xfail(reason="online service is flaky")
def test_doi_to_data_online(tmp_config: TemporaryConfiguration) -> None:
    """Checks that DOI metadata can be fetched from the online crossref service."""
    from papis.crossref import doi_to_data

    data = doi_to_data("10.1103/physrevb.89.140501")
    assert data["title"]
    assert data["author_list"]
