from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
import requests

from papis.testing import make_fake_response

if TYPE_CHECKING:
    from papis.testing import ResourceCache, TemporaryConfiguration, TemporaryLibrary


@pytest.mark.resource_setup(cachedir="resources/zenodo")
@pytest.mark.parametrize("markdownify", [True, False])
@pytest.mark.parametrize("zenodo_id", ["7391177", "10794563"])
def test_zenodo_id_to_data(
    tmp_library: TemporaryLibrary,
    resource_cache: ResourceCache,
    monkeypatch: pytest.MonkeyPatch,
    markdownify: bool,
    zenodo_id: str,
) -> None:
    import papis.zenodo

    if markdownify:
        pytest.importorskip("markdownify")
        v = "_"
    else:
        v = "_html_"
        monkeypatch.setattr(papis.zenodo, "_get_text_from_html", lambda html: html)

    infile = f"{zenodo_id}.json"
    outfile = f"{zenodo_id}{v}out.json"

    monkeypatch.setattr(
        papis.zenodo,
        "_get_zenodo_response",
        lambda zid: resource_cache.get_remote_resource(
            infile, papis.zenodo.ZENODO_URL.format(record_id=zid)
        ).decode(),
    )

    input_data = papis.zenodo.get_data(zenodo_id)
    actual_data = papis.zenodo.zenodo_data_to_papis_data(input_data)
    expected_data = resource_cache.get_local_resource(outfile, actual_data)

    assert expected_data == actual_data


@pytest.mark.parametrize("status_code", [404, 410])
def test_get_data_missing_record(
    tmp_config: TemporaryConfiguration,
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    """A 404/410 from Zenodo is treated as an absent record."""
    import papis.zenodo

    monkeypatch.setattr(
        requests.Session,
        "get",
        make_fake_response(status_code, b'{"status": 404, "message": "Not found."}'),
    )

    assert papis.zenodo.get_data("7391177") == {}


def test_get_data_http_error(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Non-OK Zenodo statuses other than 404/410 become source query errors."""
    import papis.zenodo
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(requests.Session, "get", make_fake_response(500))

    with pytest.raises(SourceQueryError, match="Could not query Zenodo"):
        papis.zenodo.get_data("7391177")


def test_get_data_request_error(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Zenodo transport failure becomes a source query error."""
    import papis.zenodo
    from papis.exceptions import SourceQueryError

    def get(self: Any, url: str, **kwargs: Any) -> Any:
        raise requests.ConnectionError("no route to host")

    monkeypatch.setattr(requests.Session, "get", get)

    with pytest.raises(SourceQueryError, match="Could not query Zenodo"):
        papis.zenodo.get_data("7391177")


@pytest.mark.parametrize("content", [b"<html>", b"[1, 2, 3]"])
def test_get_data_invalid_response(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, content: bytes
) -> None:
    """Malformed Zenodo responses become source query errors."""
    import papis.zenodo
    from papis.exceptions import SourceQueryError

    monkeypatch.setattr(requests.Session, "get", make_fake_response(200, content))

    with pytest.raises(SourceQueryError, match="Unexpected response from Zenodo"):
        papis.zenodo.get_data("7391177")
