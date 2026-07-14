"""Tests for the filesystem watcher module (``papis/server/watcher.py``).

Covers ``LibraryWatcher`` (sync methods, helpers, batching),
and the top-level ``watch_library()`` async entry point.

CRITICAL: pytest-asyncio is NOT installed. All async code MUST use
``asyncio.run()`` inside regular ``def`` test methods.
"""

from __future__ import annotations

import asyncio
import pathlib
from typing import Any
from unittest import mock

import pytest

from papis.server.watcher import LibraryWatcher, watch_library

# ===================================================================
# Helpers
# ===================================================================


class MockDoc(dict[str, Any]):
    """Minimal mock that quacks like ``papis.document.Document``.

    ``papis.document.Document`` is a ``dict`` subclass with extra
    accessors.  We only need ``get_main_folder()`` and the dict
    interface for the watcher's internal comparisons.
    """

    def __init__(
        self, folder: str | None = None, data: dict[str, Any] | None = None
    ) -> None:
        super().__init__(data or {})
        self._folder = folder

    def get_main_folder(self) -> str | None:
        return self._folder


class MockDatabase:
    """Stand-in for ``papis.database.Database``.

    Exposes the subset of methods that ``LibraryWatcher._sync_cache``
    calls.
    """

    def __init__(self) -> None:
        self._docs: list[MockDoc] = []

    # -- queries ------------------------------------------------

    def get_all_documents(self) -> list[MockDoc]:
        return list(self._docs)

    def find_by_id(self, papis_id: str) -> MockDoc | None:
        for doc in self._docs:
            if doc.get("papis_id") == papis_id:
                return doc
        return None

    def find_by_folder(self, folder: str) -> MockDoc | None:
        folder_path = pathlib.Path(folder)
        for doc in self._docs:
            doc_folder = doc.get_main_folder()
            if doc_folder and pathlib.Path(doc_folder) == folder_path:
                return doc
        return None

    # -- mutations ----------------------------------------------

    def add(self, doc: MockDoc) -> None:
        self._docs.append(doc)

    def update(self, doc: MockDoc) -> None:
        for i, existing in enumerate(self._docs):
            if existing.get("papis_id") == doc.get("papis_id"):
                self._docs[i] = doc
                return
        self._docs.append(doc)

    def delete(self, doc: MockDoc) -> None:
        self._docs.remove(doc)


# ===================================================================
# Fixtures
# ===================================================================


@pytest.fixture
def lib_path(tmp_path: pathlib.Path) -> pathlib.Path:
    """Library root inside the pytest temp directory."""
    p = tmp_path / "lib"
    p.mkdir(parents=True, exist_ok=True)
    return p


@pytest.fixture
def watcher(lib_path: pathlib.Path) -> LibraryWatcher:
    """A bare ``LibraryWatcher`` with no callback and no side-effects."""
    return LibraryWatcher(lib_name="test", info_name="info.yaml")


@pytest.fixture(autouse=True)
def _mock_papis_global_deps(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Prevent any real papis config/database initialisation.

    Every test that exercises ``_sync_cache`` must also supply a
    database mock via ``papis.database.get`` — this fixture ensures the
    function exists so the watcher doesn't crash when calling it, but
    the return value must be overridden per-test.
    """
    lib_path = tmp_path / "lib"
    lib_path.mkdir(parents=True, exist_ok=True)

    mock_lib = mock.Mock()
    mock_lib.path = str(lib_path)
    monkeypatch.setattr(
        "papis.config.get_lib_from_name", mock.Mock(return_value=mock_lib)
    )
    monkeypatch.setattr("papis.config.set_lib_from_name", mock.Mock())
    monkeypatch.setattr("papis.config.getstring", mock.Mock(return_value="info.yaml"))
    monkeypatch.setattr("papis.database.get", mock.Mock())
    monkeypatch.setattr(
        "papis.document.from_folder",
        mock.Mock(
            side_effect=RuntimeError(
                "papis.document.from_folder was not mocked for this test. "
                "Set monkeypatch.setattr('papis.document.from_folder', ...) "
                "in the test body."
            )
        ),
    )


# ===================================================================
# _sync_cache — document added
# ===================================================================


def test_sync_cache_new_document_is_added(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new info.yaml on disk adds the document to the cache."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "newdoc"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text("title: Hello\n")

    def _from_folder(folder: str) -> MockDoc:
        return MockDoc(
            folder=folder,
            data={"title": "Hello", "papis_id": "doc-001"},
        )

    monkeypatch.setattr("papis.document.from_folder", _from_folder)

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 1
    assert db._docs[0]["title"] == "Hello"
    assert db._docs[0]["papis_id"] == "doc-001"


def test_sync_cache_new_document_without_papis_id_skipped(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Document missing papis_id → skipped (read-only watcher)."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "unnamed"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text("author: Me\n")

    def _from_folder(folder: str) -> MockDoc:
        return MockDoc(folder=folder, data={"author": "Me"})

    monkeypatch.setattr("papis.document.from_folder", _from_folder)

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


# ===================================================================
# _sync_cache — document deleted
# ===================================================================


def test_sync_cache_existing_doc_deleted(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When info.yaml is removed, the document is deleted from the cache."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "toremove"
    doc_dir.mkdir(parents=True)
    info = doc_dir / "info.yaml"
    info.touch()

    existing = MockDoc(folder=str(doc_dir), data={"papis_id": "del-id"})
    db.add(existing)

    info.unlink()

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


def test_sync_cache_deleted_folder_not_in_cache(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deleting info.yaml from an untracked folder does nothing."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "unknown"
    doc_dir.mkdir(parents=True)
    info = doc_dir / "info.yaml"
    info.touch()
    info.unlink()

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


# ===================================================================
# _sync_cache — document updated
# ===================================================================


def test_sync_cache_different_contents_triggers_update(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When info.yaml changes, the cache entry is updated."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "toupdate"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text("title: Old\n")

    existing = MockDoc(
        folder=str(doc_dir),
        data={"papis_id": "upd-id", "title": "Old"},
    )
    db.add(existing)

    def _from_folder(folder: str) -> MockDoc:
        return MockDoc(
            folder=folder,
            data={"papis_id": "upd-id", "title": "New"},
        )

    monkeypatch.setattr("papis.document.from_folder", _from_folder)

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 1
    assert db._docs[0]["title"] == "New"


def test_sync_cache_same_contents_noop(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unchanged info.yaml does not disturb the cache."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "same"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text("title: Same\n")

    existing = MockDoc(
        folder=str(doc_dir),
        data={"papis_id": "same-id", "title": "Same"},
    )
    db.add(existing)

    def _from_folder(folder: str) -> MockDoc:
        return MockDoc(
            folder=folder,
            data={"papis_id": "same-id", "title": "Same"},
        )

    monkeypatch.setattr("papis.document.from_folder", _from_folder)

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 1
    assert db._docs[0]["title"] == "Same"


# ===================================================================
# _sync_cache — document moved
# ===================================================================


def test_sync_cache_folder_changed_updates_doc(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When a document moves to a new folder, the cache is updated."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    old_dir = lib_path / "old-location"
    old_dir.mkdir(parents=True)
    new_dir = lib_path / "new-location"
    new_dir.mkdir(parents=True)
    (new_dir / "info.yaml").write_text("title: Moved\n")

    existing = MockDoc(
        folder=str(old_dir),
        data={"papis_id": "mov-id", "title": "Moved"},
    )
    db.add(existing)

    def _from_folder(folder: str) -> MockDoc:
        return MockDoc(
            folder=folder,
            data={"papis_id": "mov-id", "title": "Moved"},
        )

    monkeypatch.setattr("papis.document.from_folder", _from_folder)

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(new_dir)

    assert len(db._docs) == 1
    assert db._docs[0]["papis_id"] == "mov-id"
    assert db._docs[0].get_main_folder() == str(new_dir)


# ===================================================================
# _sync_cache — missing papis_id
# ===================================================================


def test_sync_cache_papis_id_removed_from_existing_doc_deletes_it(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Existing doc loses papis_id → removed from cache."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "existing-noid"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text("title: Old\n")

    existing = MockDoc(
        folder=str(doc_dir),
        data={"papis_id": "existing-del-id", "title": "Old"},
    )
    db.add(existing)

    def _from_folder(folder: str) -> MockDoc:
        return MockDoc(folder=folder, data={"title": "Old"})

    monkeypatch.setattr("papis.document.from_folder", _from_folder)

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


def test_sync_cache_papis_id_removed_from_new_doc_skips(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """New doc without papis_id and no cache entry → skipped."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "new-noid"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text("author: skip\n")

    def _from_folder(folder: str) -> MockDoc:
        return MockDoc(folder=folder, data={"author": "skip"})

    monkeypatch.setattr("papis.document.from_folder", _from_folder)

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


# ===================================================================
# _sync_cache — malformed yaml
# ===================================================================


def test_sync_cache_empty_info_yaml(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Empty info.yaml is treated as missing → doc is skipped/removed."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "empty"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text("")

    monkeypatch.setattr(
        "papis.document.from_folder",
        mock.Mock(return_value=MockDoc(folder=str(doc_dir))),
    )

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


def test_sync_cache_from_folder_raises_exception(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A parse error in info.yaml is handled gracefully."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "broken"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text(": : invalid yaml\n")

    monkeypatch.setattr(
        "papis.document.from_folder",
        mock.Mock(side_effect=RuntimeError("parse error")),
    )

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


def test_sync_cache_non_existent_info_yaml_without_cache(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No info.yaml and no cache entry → no-op (not an error)."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "ghost"
    doc_dir.mkdir(parents=True)
    # Do NOT create info.yaml

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


def test_sync_cache_empty_info_yaml_on_existing_doc_deletes_it(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Empty/unparseable info.yaml on an existing doc → delete from cache."""
    db = MockDatabase()
    monkeypatch.setattr("papis.database.get", mock.Mock(return_value=db))

    doc_dir = lib_path / "existing-bad"
    doc_dir.mkdir(parents=True)
    (doc_dir / "info.yaml").write_text("title: Old\n")

    existing = MockDoc(
        folder=str(doc_dir),
        data={"papis_id": "bad-del-id", "title": "Old"},
    )
    db.add(existing)

    monkeypatch.setattr(
        "papis.document.from_folder",
        mock.Mock(return_value=MockDoc(folder=str(doc_dir))),
    )

    watcher = LibraryWatcher(lib_name="test", info_name="info.yaml")
    watcher._sync_cache(doc_dir)

    assert len(db._docs) == 0


# ===================================================================
# find_by_folder
# ===================================================================


def test_find_by_folder_matching_folder_found() -> None:
    db = MockDatabase()
    doc = MockDoc(folder="/lib/abc", data={"papis_id": "x"})
    db.add(doc)
    result = db.find_by_folder("/lib/abc")
    assert result is doc


def test_find_by_folder_no_matching_folder_returns_none() -> None:
    db = MockDatabase()
    doc = MockDoc(folder="/lib/abc", data={"papis_id": "x"})
    db.add(doc)
    result = db.find_by_folder("/lib/other")
    assert result is None


def test_find_by_folder_empty_database() -> None:
    db = MockDatabase()
    result = db.find_by_folder("/lib/abc")
    assert result is None


def test_find_by_folder_multiple_docs_correct_one_found() -> None:
    db = MockDatabase()
    db.add(MockDoc(folder="/lib/a", data={"papis_id": "a"}))
    db.add(MockDoc(folder="/lib/b", data={"papis_id": "b"}))
    result = db.find_by_folder("/lib/b")
    assert result is not None
    assert result.get("papis_id") == "b"


def test_find_by_folder_doc_without_folder_skipped() -> None:
    db = MockDatabase()
    db.add(MockDoc(folder=None, data={"papis_id": "x"}))
    result = db.find_by_folder("/lib/abc")
    assert result is None


# ===================================================================
# Debounce
# ===================================================================


def test_debounce_cancels_previous(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "papis.database.get",
        mock.Mock(return_value=MockDatabase()),
    )
    monkeypatch.setattr(
        "papis.document.from_folder",
        mock.Mock(return_value=MockDoc(folder=str(lib_path / "folder1"))),
    )

    watcher = LibraryWatcher(
        lib_name="test",
        info_name="info.yaml",
        debounce=0.05,
    )

    async def _run() -> None:
        w = watcher
        f1 = lib_path / "folder1"
        existing = w._debounce_tasks.get(f1)
        if existing is not None:
            existing.cancel()
        task1 = asyncio.create_task(w._debounced_resolve(f1))
        w._debounce_tasks[f1] = task1

        existing = w._debounce_tasks.get(f1)
        if existing is not None:
            existing.cancel()
        task2 = asyncio.create_task(w._debounced_resolve(f1))
        w._debounce_tasks[f1] = task2

        await asyncio.sleep(0)
        assert task1.cancelled()
        assert not task2.done()
        await task2
        assert task2.done()

    asyncio.run(_run())


def test_debounce_different_folders_independent(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "papis.database.get",
        mock.Mock(return_value=MockDatabase()),
    )
    monkeypatch.setattr(
        "papis.document.from_folder",
        mock.Mock(return_value=MockDoc(folder=str(lib_path / "f"))),
    )

    watcher = LibraryWatcher(
        lib_name="test",
        info_name="info.yaml",
        debounce=0.05,
    )

    async def _run() -> None:
        w = watcher
        f1 = lib_path / "folder1"
        f2 = lib_path / "folder2"
        for folder in (f1, f2):
            existing = w._debounce_tasks.get(folder)
            if existing is not None:
                existing.cancel()
            task = asyncio.create_task(w._debounced_resolve(folder))
            w._debounce_tasks[folder] = task

        assert len(w._debounce_tasks) == 2
        assert not w._debounce_tasks[f1].done()
        assert not w._debounce_tasks[f2].done()

        await asyncio.gather(
            w._debounce_tasks[f1],
            w._debounce_tasks[f2],
            return_exceptions=True,
        )

    asyncio.run(_run())


# ===================================================================
# watch_library (top-level entry point)
# ===================================================================


def test_watch_library_creates_watcher_and_runs(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """watch_library should instantiate LibraryWatcher and call run()."""
    run_called = False

    class WatcherSpy(LibraryWatcher):
        async def run(self) -> None:  # ruff:ignore[no-self-use]
            nonlocal run_called
            run_called = True

    monkeypatch.setattr(
        "papis.server.watcher.LibraryWatcher",
        WatcherSpy,
    )

    async def _run() -> None:
        await watch_library(
            lib_name="test",
            info_name="info.yaml",
            debounce=0.1,
        )

    asyncio.run(_run())

    assert run_called


def test_watch_library_handles_cancellation_gracefully(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``watch_library`` tasks are cancellable without error."""
    watched: list[str] = []

    class WatcherNoOp(LibraryWatcher):
        async def run(self) -> None:  # ruff:ignore[no-self-use]
            watched.append("run-called")
            await asyncio.Event().wait()

    monkeypatch.setattr(
        "papis.server.watcher.LibraryWatcher",
        WatcherNoOp,
    )

    async def _run() -> None:
        task = asyncio.create_task(
            watch_library(lib_name="test", info_name="info.yaml"),
        )
        await asyncio.sleep(0.02)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(_run())

    assert watched == ["run-called"]


def test_watch_library_passes_arguments(
    lib_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify that all keyword arguments are forwarded."""
    captured: dict[str, Any] = {}

    class WatcherCapture(LibraryWatcher):
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

        async def run(self) -> None:
            pass

    monkeypatch.setattr(
        "papis.server.watcher.LibraryWatcher",
        WatcherCapture,
    )

    async def _run() -> None:
        await watch_library(
            lib_name="mylib",
            info_name="info.yaml",
            debounce=0.5,
        )

    asyncio.run(_run())

    assert captured["lib_name"] == "mylib"
    assert captured["info_name"] == "info.yaml"
    assert captured["debounce"] == pytest.approx(0.5)
