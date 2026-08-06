from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

import papis.config
import papis.database

if TYPE_CHECKING:
    from papis.testing import TemporaryLibrary

PAPIS_DB_BACKENDS = ["papis", "sqlite"]

try:
    import whoosh  # ruff:ignore[unused-import]
    PAPIS_DB_BACKENDS.append("whoosh")
except ImportError:
    pass

PAPIS_DB_SETTINGS = [{"settings": {"database-backend": b}} for b in PAPIS_DB_BACKENDS]


@pytest.mark.parametrize("tmp_library", PAPIS_DB_SETTINGS, indirect=True)
def test_database_paths(tmp_library: TemporaryLibrary) -> None:
    db = papis.database.get()

    assert db is not None
    assert db.get_backend_name() == papis.config.getstring("database-backend")
    assert db.lib.name == papis.config.get_lib_name()
    assert db.lib.path == papis.config.get_lib().path
    assert db.get_all_query_string() == papis.database.get_all_query_string()

    docs = db.get_all_documents()
    assert len(docs) > 0


@pytest.mark.parametrize("tmp_library", PAPIS_DB_SETTINGS, indirect=True)
def test_database_query(tmp_library: TemporaryLibrary) -> None:
    db = papis.database.get()
    docs = db.get_all_documents()

    query_docs = db.query_dict({"title": docs[0]["title"]})
    assert len(query_docs) == 1
    assert query_docs[0] == docs[0]


@pytest.mark.parametrize("tmp_library", PAPIS_DB_SETTINGS, indirect=True)
def test_database_update(tmp_library: TemporaryLibrary) -> None:
    db = papis.database.get()
    docs = db.get_all_documents()

    title = f"title for {__name__}::test_update"
    doc = docs[0]
    doc["title"] = title
    doc.save()
    db.update(doc)

    docs = db.query_dict({"title": "test_update"})
    assert len(docs) == 1
    assert docs[0]["title"] == title


@pytest.mark.parametrize("tmp_library", PAPIS_DB_SETTINGS, indirect=True)
def test_database_delete(tmp_library: TemporaryLibrary) -> None:
    db = papis.database.get()

    docs = db.get_all_documents()
    ndocs = len(docs)
    db.delete(docs[0])

    ndocs_after_delete = len(db.get_all_documents())
    assert ndocs == ndocs_after_delete + 1


@pytest.mark.parametrize("tmp_library", PAPIS_DB_SETTINGS, indirect=True)
def test_database_add(tmp_library: TemporaryLibrary) -> None:
    db = papis.database.get()
    docs = db.get_all_documents()
    ndocs = len(docs)

    from papis.document import from_data
    doc = from_data({
        "author": "A. Litt and C. Eliasmith and F. W. Kroon and S. Weinstein",
        "title": "Is the Brain a Quantum Computer?",
        "journal": "Cognitive Science",
        })

    import tempfile
    with tempfile.TemporaryDirectory(dir=tmp_library.tmpdir) as tmp:
        doc.set_folder(tmp)
        doc.save()
        db.add(doc)

        ndocs_after_add = len(db.get_all_documents())
        assert ndocs == ndocs_after_add - 1


@pytest.mark.parametrize("tmp_library", PAPIS_DB_SETTINGS, indirect=True)
def test_database_cache_same_library_via_different_paths(
    tmp_library: TemporaryLibrary,
) -> None:
    """:func:`papis.database.get` returns the same library instance regardless of
    whether it was resolved via :func:`~papis.config.get_lib` or
    :func:`~papis.config.get_lib_from_name`."""
    db_via_current = papis.database.get()
    lib_name = papis.config.get_lib_name()

    db_via_name = papis.database.get(library_name=lib_name)

    assert db_via_current is db_via_name


@pytest.mark.parametrize("tmp_library", PAPIS_DB_SETTINGS, indirect=True)
def test_find_by_folder(tmp_library: TemporaryLibrary) -> None:
    """``find_by_folder`` returns the correct document or ``None``."""
    db = papis.database.get()

    docs = db.get_all_documents()
    assert len(docs) > 0

    doc = docs[0]
    folder = doc.get_main_folder()
    assert folder is not None

    found = db.find_by_folder(folder)
    assert found is not None
    assert found["papis_id"] == doc["papis_id"]

    # matching is case-sensitive, like 'query_paged'
    name = os.path.basename(folder)
    if name.upper() != name:
        wrong_case = os.path.join(os.path.dirname(folder), name.upper())
        assert db.find_by_folder(wrong_case) is None

    # Non-existent folder returns None
    assert db.find_by_folder("/nonexistent/path/to/doc") is None
