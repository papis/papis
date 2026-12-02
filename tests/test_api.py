"""Tests for :mod:`papis.api`."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import papis.api
import papis.config
from papis.testing import PAPIS_TEST_DOCUMENTS

if TYPE_CHECKING:
    from papis.server.models import DocumentsResponse
    from papis.testing import TemporaryLibrary


def _ids(page: DocumentsResponse) -> list[str]:
    """Extract papis_ids from a documents response page."""
    return [doc.metadata["papis_id"] for doc in page.documents]


def test_find_duplicate_warns_on_query_error(
    tmp_library: TemporaryLibrary,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failing key query is logged and treated as a miss."""

    def _raise(*args: object, **kwargs: object) -> object:
        raise RuntimeError("database exploded")

    monkeypatch.setattr(papis.api, "get_documents", _raise)

    with caplog.at_level(logging.WARNING):
        result = papis.api.find_duplicate("test", {"doi": "10.1234/x"})

    assert result is None
    assert "Could not use field 'doi' to check for duplicates" in caplog.text


def test_documents_to_query_skips_missing_ids() -> None:
    """Records without an id are skipped instead of producing empty terms."""
    from papis.id import ID_KEY_NAME

    docs = [{ID_KEY_NAME: "abc"}, {"title": "no id"}]
    assert papis.api.documents_to_query(docs) == "papis_id:abc"

    # an empty query would select the whole library
    with pytest.raises(ValueError):
        papis.api.documents_to_query([{"title": "no id"}])


def test_get_documents_paged(tmp_library: TemporaryLibrary) -> None:
    """limit/offset return pages with total, covering all documents."""
    total = len(PAPIS_TEST_DOCUMENTS)

    page1 = papis.api.get_documents("test", limit=3, offset=0)
    assert len(page1.documents) == 3
    assert page1.total == total
    assert page1.limit == 3
    assert page1.offset == 0

    page2 = papis.api.get_documents("test", limit=3, offset=3)
    assert len(page2.documents) == 3

    page3 = papis.api.get_documents("test", limit=3, offset=6)
    assert len(page3.documents) == 2
    assert page3.total == total

    ids = _ids(page1) + _ids(page2) + _ids(page3)
    assert len(ids) == total
    assert len(set(ids)) == total  # no overlap between pages


def test_get_documents_returns_records_and_folders(
    tmp_library: TemporaryLibrary,
) -> None:
    """Documents carry plain metadata and a server-relative folder."""
    page = papis.api.get_documents("test")
    assert len(page.documents) == len(PAPIS_TEST_DOCUMENTS)
    for document in page.documents:
        assert type(document.metadata) is dict
        assert not Path(document.folder).is_absolute()
        assert (Path(tmp_library.libdir) / document.folder).is_dir()


def test_get_documents_conditional_304(tmp_library: TemporaryLibrary) -> None:
    """Passing the version of a previous response yields None."""
    page = papis.api.get_documents("test")
    assert len(page.documents) == len(PAPIS_TEST_DOCUMENTS)

    unchanged = papis.api.get_documents("test", version=page.version)
    assert unchanged is None


def test_get_document(tmp_library: TemporaryLibrary) -> None:
    """get_document returns the same record and folder as the list endpoint."""
    document = papis.api.get_documents("test").documents[0]
    doc_id = document.metadata["papis_id"]

    fetched = papis.api.get_document("test", doc_id)
    assert fetched.metadata["papis_id"] == doc_id
    assert fetched.folder == document.folder


def test_get_document_version_and_304(tmp_library: TemporaryLibrary) -> None:
    """get_document returns the version and None on 304."""
    doc = papis.api.get_documents("test").documents[0]
    doc_id = doc.metadata["papis_id"]

    fetched = papis.api.get_document("test", doc_id)
    assert fetched is not None
    assert fetched.metadata["papis_id"] == doc_id

    unchanged = papis.api.get_document("test", doc_id, version=fetched.version)
    assert unchanged is None


def test_update_document_with_matching_version(tmp_library: TemporaryLibrary) -> None:
    """modify_document succeeds with the current version."""
    doc = papis.api.get_documents("test").documents[0]
    doc_id = doc.metadata["papis_id"]

    updated = papis.api.modify_document(
        "test",
        doc_id,
        data={"title": "Updated title"},
        version=0,
    )
    assert updated.metadata["title"] == "Updated title"

    result = papis.api.get_documents("test", query='title:"Updated title"')
    assert len(result.documents) == 1


def test_update_document_version_mismatch(tmp_library: TemporaryLibrary) -> None:
    """A stale version is rejected with 412 version-mismatch."""
    from papis.client import PapisApiError

    doc = papis.api.get_documents("test").documents[0]
    doc_id = doc.metadata["papis_id"]

    with pytest.raises(PapisApiError) as exc_info:
        papis.api.modify_document("test", doc_id, data={"title": "Nope"}, version=1)

    assert exc_info.value.status_code == 412
    assert exc_info.value.type == "/errors/version-mismatch"


def test_update_document(tmp_library: TemporaryLibrary) -> None:
    """modify_document returns the updated record."""
    document = papis.api.get_documents("test").documents[0]
    doc_id = document.metadata["papis_id"]

    updated = papis.api.modify_document(
        "test",
        doc_id,
        data={"title": "Updated title"},
    )
    assert updated.metadata["title"] == "Updated title"

    result = papis.api.get_documents("test", query='title:"Updated title"')
    assert len(result.documents) == 1


def test_update_document_folder_tri_state(tmp_library: TemporaryLibrary) -> None:
    """An omitted folder leaves it, *None* resets it, a value moves."""
    papis.config.set("add-folder-name", "reset-{doc[papis_id]}")
    created = papis.api.create_document(
        "test", {"title": "Tri State"}, folder="keep-me"
    )
    doc_id = created.metadata["papis_id"]
    assert created.folder == "keep-me"

    # absent: a metadata update does not move the document
    updated = papis.api.modify_document("test", doc_id, data={"title": "Tri State v2"})
    assert updated.folder == "keep-me"

    # null: back to the folder given by the add-folder-name option
    updated = papis.api.modify_document("test", doc_id, folder=None)
    assert updated.folder == f"reset-{doc_id}"
    assert (Path(tmp_library.libdir) / updated.folder).is_dir()

    # value: an explicit move
    updated = papis.api.modify_document("test", doc_id, folder="moved-here")
    assert updated.folder == "moved-here"
    assert (Path(tmp_library.libdir) / "moved-here").is_dir()
    assert not (Path(tmp_library.libdir) / "keep-me").exists()


def test_delete_document(tmp_library: TemporaryLibrary) -> None:
    """delete_document removes the document."""
    document = papis.api.get_documents("test").documents[0]
    doc_id = document.metadata["papis_id"]

    papis.api.delete_document("test", doc_id)

    documents = papis.api.get_documents("test").documents
    assert len(documents) == len(PAPIS_TEST_DOCUMENTS) - 1


def test_delete_document_with_matching_version(tmp_library: TemporaryLibrary) -> None:
    """delete_document accepts a version and removes the document."""
    doc = papis.api.get_documents("test").documents[0]
    doc_id = doc.metadata["papis_id"]

    papis.api.delete_document("test", doc_id, version=0)

    result = papis.api.get_documents("test")
    assert len(result.documents) == len(PAPIS_TEST_DOCUMENTS) - 1


def test_create_document_with_nested_folder(tmp_library: TemporaryLibrary) -> None:
    """create_document sends ``folder`` only; every component is normalized."""
    document = papis.api.create_document(
        "test",
        {"title": "Nested Client"},
        folder="Papers 2024/Paper Title",
    )

    assert document.folder == "papers-2024/paper-title"
