"""Filesystem watcher for external library changes.

The file-system watcher is read-only. Invalid documents (corrupted or with missing
``papis_id``) are treated as non-existent/deleted.

We depend on the ``watchfiles`` library, and hence on kernel notification, which might
not work on networked storage.

The `whoosh` backend isn't supported because we cannot detect changes to ``info.yaml``s
as they are re-read from disk on each query.
"""

from __future__ import annotations

import asyncio
import pathlib

from watchfiles import Change, awatch

import papis.config
import papis.database
import papis.document
import papis.logging

logger = papis.logging.get_logger(__name__)


class LibraryWatcher:
    """Watches a library's directory tree for changes and updates the database."""

    def __init__(
        self,
        lib_name: str,
        info_name: str,
        debounce: float = 0.25,
    ) -> None:
        self._lib_name = lib_name
        self._lib_path = pathlib.Path(papis.config.get_lib_from_name(lib_name).path)
        self._info_name = info_name
        self._db = papis.database.get(lib_name)

        self._debounce_interval = debounce
        self._debounce_tasks: dict[pathlib.Path, asyncio.Task[None]] = {}

    async def run(self) -> None:
        """Run the watcher loop. Returns when cancelled."""
        try:
            async for changes in awatch(
                self._lib_path,
                watch_filter=lambda _, path: pathlib.Path(path).name == self._info_name,
            ):
                self._on_watchfiles_batch(changes)
        except asyncio.CancelledError:
            pass
        finally:
            for task in self._debounce_tasks.values():
                task.cancel()
            self._debounce_tasks.clear()

    def _on_watchfiles_batch(
        self,
        changes: set[tuple[Change, str]],
    ) -> None:
        """Process one batch of filesystem events from awatch."""
        folders: set[pathlib.Path] = set()
        for _, path in changes:
            folders.add(pathlib.Path(path).parent)

        # Debounce each folder
        for folder in folders:
            existing = self._debounce_tasks.get(folder)
            if existing is not None:
                existing.cancel()
            task = asyncio.create_task(self._debounced_resolve(folder))
            self._debounce_tasks[folder] = task

    async def _debounced_resolve(self, folder: pathlib.Path) -> None:
        """Wait, then resolve the folder and sync the cache."""
        try:
            await asyncio.sleep(self._debounce_interval)
        except asyncio.CancelledError:
            return

        self._debounce_tasks.pop(folder, None)
        self._sync_cache(folder)

    def _remove_from_db(self, doc_folder: pathlib.Path) -> None:
        """If a document with folder *doc_folder* is in the db, remove it."""
        old_doc = self._db.find_by_folder(str(doc_folder))
        if old_doc is None:
            return
        self._db.delete(old_doc)

    def _sync_cache(self, doc_folder: pathlib.Path) -> None:
        """Update the database cache to match the filesystem state."""
        info_file = doc_folder / self._info_name

        fresh_doc = None
        papis_id = None
        if info_file.exists():
            try:
                fresh_doc = papis.document.from_folder(str(doc_folder))
                papis_id = fresh_doc.get("papis_id")
            except Exception:
                logger.debug(
                    "Could not read info.yaml in %s - removing from cache",
                    doc_folder,
                    exc_info=True,
                )

        # removed document
        if fresh_doc is None or papis_id is None:
            self._remove_from_db(doc_folder)
            return

        existing = self._db.find_by_id(papis_id)
        if existing is None:
            existing = self._db.find_by_folder(str(doc_folder))

        # new document
        if existing is None:
            self._db.add(fresh_doc)
            return

        old_folder = existing.get_main_folder()

        # moved document
        if old_folder and pathlib.Path(old_folder) != doc_folder:
            self._db.update(fresh_doc)
            return

        # updated document
        if existing != fresh_doc:
            self._db.update(fresh_doc)


async def watch_library(
    lib_name: str,
    info_name: str,
    debounce: float = 0.25,
) -> None:
    """Watch a single library for external changes.

    This is the top-level entry point called from the FastAPI lifespan.
    It creates a ``LibraryWatcher`` and drives its ``run()`` loop until
    cancelled.

    :param lib_name: Library name.
    :param info_name: The info file name (e.g. ``info.yaml``).
    :param debounce: Time to wait after the filesystem event before resolving it.
    """
    watcher = LibraryWatcher(
        lib_name=lib_name,
        info_name=info_name,
        debounce=debounce,
    )
    await watcher.run()
