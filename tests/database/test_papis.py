from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from papis.testing import TemporaryLibrary


@pytest.mark.library_setup(settings={"database-backend": "papis"})
def test_database_query(tmp_library: TemporaryLibrary) -> None:
    from papis.database import get_database

    db = get_database()
    db.initialize()

    from papis.database.cache import PickleDatabase

    assert isinstance(db, PickleDatabase)
    assert db.get_backend_name() == "papis"

    docs = db.query(".")
    all_docs = db.get_all_documents()
    assert len(docs) > 0
    assert len(docs) == len(all_docs)

    # NOTE: the filepath is only created once a document is queried
    assert os.path.exists(db.get_cache_path())


@pytest.mark.library_setup(settings={"database-backend": "papis"})
def test_database_reload(tmp_library: TemporaryLibrary) -> None:
    from papis.database import get_database

    db = get_database()

    from papis.database.cache import PickleDatabase

    assert isinstance(db, PickleDatabase)

    ndocs = len(db.get_all_documents())

    db._save_documents()
    db.documents = None

    ndocs_reload = len(db.get_all_documents())
    assert ndocs == ndocs_reload


@pytest.mark.library_setup(settings={"database-backend": "papis"})
def test_database_missing(tmp_library: TemporaryLibrary) -> None:
    from papis.database import get_database

    db = get_database()

    from papis.database.cache import PickleDatabase

    assert isinstance(db, PickleDatabase)

    docs = db.get_all_documents()
    doc = docs[0]
    db.delete(doc)

    with pytest.raises(Exception, match="Document could not be found"):
        db._locate_document(doc)


def test_filter_documents() -> None:
    from papis.database.cache import filter_documents
    from papis.document import from_data

    document = from_data({"author": "einstein"})

    assert len(filter_documents([document], search="einstein")) == 1
    assert len(filter_documents([document], search="author : ein")) == 1
    assert len(filter_documents([document], search="title : ein")) != 1


@pytest.mark.library_setup(settings={"database-backend": "papis"})
def test_cache_path(tmp_library: TemporaryLibrary) -> None:
    from papis.database import get_database

    db = get_database()
    _ = db.get_all_documents()

    assert os.path.exists(db.get_cache_path())
    assert not os.path.isdir(db.get_cache_path())
    assert os.path.isfile(db.get_cache_path())

    db.clear()

    assert not os.path.exists(db.get_cache_path())


@pytest.mark.library_setup(settings={"database-backend": "papis"})
def test_database_save_is_atomic(
    tmp_library: TemporaryLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pickle

    import papis.database
    from papis.database.cache import PickleDatabase

    db = papis.database.get_database()
    assert isinstance(db, PickleDatabase)
    docs = db.get_all_documents()
    cache_path = db.get_cache_path()
    with open(cache_path, "rb") as fd:
        original = fd.read()

    def failing_dump(obj, fd, *args, **kwargs):
        fd.write(b"truncated")
        raise RuntimeError("write interrupted")

    with monkeypatch.context() as m:
        m.setattr(pickle, "dump", failing_dump)
        with pytest.raises(RuntimeError, match="write interrupted"):
            db._save_documents()

    with open(cache_path, "rb") as fd:
        assert fd.read() == original

    papis.database.clear_cached()
    reloaded = papis.database.get_database().get_all_documents()
    assert len(reloaded) == len(docs)

    cache_dir = os.path.dirname(cache_path)
    basename = os.path.basename(cache_path)
    assert set(os.listdir(cache_dir)) <= {basename, f"{basename}.lock"}


@pytest.mark.library_setup(settings={"database-backend": "papis"})
def test_database_missing_library_directory(
    tmp_library: TemporaryLibrary, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    import papis.database

    db = papis.database.get_database()
    ndocs = len(db.get_all_documents())
    cache_path = db.get_cache_path()
    db.clear()
    assert not os.path.exists(cache_path)
    papis.database.clear_cached()

    moved_libdir = f"{tmp_library.libdir}.away"
    os.rename(tmp_library.libdir, moved_libdir)
    try:
        caplog.set_level(logging.ERROR)
        db = papis.database.get_database()

        assert db.get_all_documents() == []
        assert not os.path.exists(cache_path)
        assert any(
            "does not exist" in record.getMessage()
            and tmp_library.libdir in record.getMessage()
            for record in caplog.records
        )
    finally:
        os.rename(moved_libdir, tmp_library.libdir)

    papis.database.clear_cached()
    db = papis.database.get_database()
    assert len(db.get_all_documents()) == ndocs
    assert os.path.exists(cache_path)


def _add_document_concurrently(
    doc_folder: str,
    title: str,
    ready_file: str,
    start_file: str,
) -> None:
    import time

    import papis.config
    import papis.database
    from papis.document import from_data

    papis.config.reset_configuration()
    db = papis.database.get_database()
    assert len(db.get_all_documents()) > 0

    os.makedirs(doc_folder, exist_ok=True)
    doc = from_data({"title": title})
    doc.set_folder(doc_folder)
    doc.save()

    with open(ready_file, "w", encoding="utf-8") as fd:
        fd.write("ready")

    deadline = time.monotonic() + 30.0
    while not os.path.exists(start_file):
        if time.monotonic() > deadline:
            raise TimeoutError("timed out waiting for start file")
        time.sleep(0.01)

    db.add(doc)


@pytest.mark.library_setup(settings={"database-backend": "papis"})
def test_database_concurrent_add(tmp_library: TemporaryLibrary) -> None:
    import multiprocessing
    import time

    import papis.database

    db = papis.database.get_database()
    initial = len(db.get_all_documents())

    start_file = os.path.join(tmp_library.tmpdir, "start")
    context = multiprocessing.get_context("spawn")
    processes = []
    ready_files = []
    for i, title in enumerate(["Concurrent 1", "Concurrent 2"]):
        ready_file = os.path.join(tmp_library.tmpdir, f"ready-{i}")
        ready_files.append(ready_file)
        doc_folder = os.path.join(tmp_library.tmpdir, f"concurrent-{i}")
        process = context.Process(
            target=_add_document_concurrently,
            args=(doc_folder, title, ready_file, start_file),
        )
        process.start()
        processes.append(process)

    try:
        deadline = time.monotonic() + 30.0
        while not all(os.path.exists(f) for f in ready_files):
            if any(p.exitcode is not None for p in processes):
                pytest.fail("worker exited before all workers were ready")
            if time.monotonic() > deadline:
                pytest.fail("timed out waiting for workers to be ready")
            time.sleep(0.05)

        with open(start_file, "w", encoding="utf-8") as fd:
            fd.write("go")

        for process in processes:
            process.join(timeout=30.0)
            if process.is_alive():
                pytest.fail("worker timed out")
            assert process.exitcode == 0
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join(timeout=5.0)

    papis.database.clear_cached()
    docs = papis.database.get_database().get_all_documents()
    titles = {doc["title"] for doc in docs}
    assert len(docs) == initial + 2
    assert {"Concurrent 1", "Concurrent 2"} <= titles
