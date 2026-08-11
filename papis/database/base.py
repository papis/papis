from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from typing_extensions import deprecated

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from papis.document import Document
    from papis.library import Library
    from papis.server.events import DBEventType


def get_cache_file_name(libpath: str) -> str:
    """Create a cache file name out of the path of a given directory.

    :param libpath: folder name to be used as a seed for the cache name.
    :returns: a name for the cache file specific to *libpath*.

    >>> get_cache_file_name('path/to/my/lib')
    'a8c689820a94babec20c5d6269c7d488-lib'
    >>> get_cache_file_name('papers')
    'a566b2bebc62611dff4cdaceac1a7bbd-papers'
    """
    import hashlib

    digest = hashlib.md5(libpath.encode()).hexdigest()
    return f"{digest}-{os.path.basename(libpath)}"


def get_cache_file_path(libpath: str) -> str:
    """Get the full path to the cache file.

    :param libpath: a cache file specific for the given library path.
    """
    from papis.utils import get_cache_home

    cache_name = get_cache_file_name(libpath)
    folder = os.path.join(get_cache_home(), "database")
    if not os.path.exists(folder):
        os.makedirs(folder)

    return os.path.join(folder, cache_name)


class Database(ABC):
    """Abstract base class for Papis caching database backends."""

    def __init__(self, library: Library | None = None) -> None:
        if library is None:
            from papis.config import get_lib

            library = get_lib()

        from papis.library import Library

        if not isinstance(library, Library):
            raise TypeError(f"Provided library has unsupported type: {type(library)}")

        self.lib = library
        self._on_change_callback: (
            Callable[[DBEventType, Document | None], None] | None
        ) = None

    def _resolve_sort(
        self,
        query: str,
        sort: str | None,
        reverse: bool | None,
    ) -> tuple[str | None, bool]:
        """Resolve the effective sort field and direction for a paged query.

        Returns ``(None, False)`` when the backend's default ordering should be kept
        (relevance for searches, natural order for browse). The direction is only
        meaningful together with a sort field.
        """
        import papis.config

        sort_field = sort
        if sort_field is None and query == self.get_all_query_string():
            sort_field = papis.config.get("sort-field")

        if sort_field is None:
            return None, False

        sort_reverse = (
            reverse
            if reverse is not None
            else papis.config.getboolean("sort-reverse") or False
        )
        return sort_field, sort_reverse

    @abstractmethod
    def get_backend_name(self) -> str:
        """Get the name of the database backend.

        This name has to match the one used in the configuration file in the
        :confval:`database-backend` setting.
        """

    @abstractmethod
    def get_cache_path(self) -> str:
        """Get the path to the database cache file (or directory)."""

    @abstractmethod
    def get_all_query_string(self) -> str:
        """Get the default query string that will match all documents."""

    @abstractmethod
    def initialize(self) -> None:
        """Initialize the caching database backend.

        This can involve creating any necessary directories, opening files, etc.
        This function should be called in the constructor of the database class,
        as needed.
        """

    @abstractmethod
    def clear(self) -> None:
        """Clear the database by removing all files and directories.

        After clearing the database, calling :meth:`initialize` may be necessary
        to ensure that it is in the correct state.
        """

    @abstractmethod
    def add(self, document: Document) -> None:
        """Add a new document to the database."""

    @abstractmethod
    def update(self, document: Document) -> None:
        """Replace an existing document in the database."""

    @abstractmethod
    def delete(self, document: Document) -> None:
        """Remove a document from the database."""

    @abstractmethod
    def query(self, query_string: str) -> list[Document]:
        """Find a document in the database by the given *query_string*.

        The query string can have a more complex syntax based on the database
        backend.
        """

    @abstractmethod
    def query_dict(self, query: dict[str, str]) -> list[Document]:
        """Find a document in the database that matches the keys in *query*."""

    @abstractmethod
    def get_all_documents(self) -> list[Document]:
        """Get all documents in the database."""

    def query_paged(
        self,
        query: str,
        *,
        folder: str | None = None,
        ids: Collection[str] | None = None,
        sort: str | None = None,
        reverse: bool | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        """Return a paged, sorted, filtered view of documents.

        :param query: A query string in the backend's syntax. It is passed to
            the backend unchanged (like :meth:`query`); use
            :meth:`get_all_query_string` to match all documents.
        :param folder: A folder path prefix relative to the library root, in local
            path syntax. Only documents whose folder equals or is a descendant of
            this prefix are included.
        :param ids: A collection of Papis IDs. Only documents whose ID is in
            this collection are included. An empty collection matches no
            documents; ``None`` does not filter by ID.
        :param sort: A document metadata key to sort by. Documents missing the key sort
            last in both directions. ``None`` keeps the backend's default
            ordering: relevance for searches, and the configured ``sort-field``
            for non-query (browse) requests (see :meth:`_resolve_sort`).
        :param reverse: If *True*, sort descending. ``None`` falls back to the
            configured ``sort-reverse``.
        :param limit: Maximum number of documents to return. ``None`` means unlimited.
        :param offset: Number of matching documents to skip.
        :returns: A tuple ``(page, total)`` where *page* is the requested slice of
            matching documents and *total* is the count of all matching documents.

        The default implementation materialises all matching documents in
        memory via :meth:`query` and applies the filters, sort, and page
        slice in Python; backends may override it for better performance.
        """
        from pathlib import Path

        sort, reverse = self._resolve_sort(query, sort, reverse)
        docs = self.query(query)
        if ids is not None:
            from papis.id import ID_KEY_NAME

            docs = [d for d in docs if str(d.get(ID_KEY_NAME)) in ids]
        if folder is not None:
            # NOTE: We compare '.parts' rather than paths since path equality ignores
            # case on Windows, but doing this in the Sqlite backend is complex. Also
            # this allows us to handle Windows file-systems that are case-sensitive
            # (e.g. network-attache storage).
            prefix = Path(self.lib.path) / folder
            parts = prefix.parts

            docs = [
                d
                for d in docs
                if (f := d.get_main_folder()) is not None
                and Path(f).parts[: len(parts)] == parts
            ]

        if sort is not None:
            from papis.document import sort as sort_documents

            docs = sort_documents(docs, sort, reverse=reverse)

        total = len(docs)
        page = docs[offset:] if limit is None else docs[offset : offset + limit]
        return page, total

    def find_by_id(self, identifier: str) -> Document | None:
        """Find a document in the library by its Papis ID *identifier*."""
        from papis.id import ID_KEY_NAME

        results = self.query_dict({ID_KEY_NAME: identifier})
        if len(results) > 1:
            raise ValueError(f"More than one document matches the ID '{identifier}'")

        return results[0] if results else None

    @abstractmethod
    def find_by_folder(self, folder: str) -> Document | None:
        """Find a document in the library by its *folder* path, in local path syntax."""

    def maybe_compute_id(self, doc: Document) -> str:
        """Compute a Papis ID for the document *doc*.

        If the document already has an ID, then the document is skipped and the
        ID is not checked for duplicates. Otherwise a new unique ID is created
        and the document :ref:`info.yaml <info-file>` is updated accordingly.
        """
        from papis.id import ID_KEY_NAME, compute_an_id

        if (new_id := doc.get(ID_KEY_NAME)) is not None:
            return str(new_id)

        # NOTE: `compute_an_id` adds a random seed to the ID, so this is quite
        # unlikely to become an infinite loop
        new_id = compute_an_id(doc)
        while self.query_dict({ID_KEY_NAME: new_id}):
            new_id = compute_an_id(doc)

        # FIXME: Should this save the document?
        doc[ID_KEY_NAME] = new_id
        doc.save()

        return new_id

    @deprecated(
        "Calling 'Database.get_lib()' directly is deprecated and will be removed in "
        "Papis v0.16. Use the 'Database.lib.name' member directly."
    )
    def get_lib(self) -> str:
        return self.lib.name

    @deprecated(
        "Calling 'Database.get_dirs' directly is deprecated and will be removed in "
        "Papis v0.16. Use the 'Database.lib.path' member directly."
    )
    def get_dirs(self) -> list[str]:
        return [self.lib.path]

    @deprecated(
        "'Database.get_id_key' is deprecated and will be removed in Papis v0.16. "
        "Use 'papis.id.ID_KEY_NAME' instead."
    )
    @staticmethod
    def get_id_key() -> str:
        from papis.id import ID_KEY_NAME

        return ID_KEY_NAME

    def set_on_change_callback(
        self, callback: Callable[[DBEventType, Document | None], None]
    ) -> None:
        """Register a callback to be notified of database mutations."""
        self._on_change_callback = callback

    def _trigger_on_change_callback(
        self, change_type: DBEventType, document: Document | None = None
    ) -> None:
        """Fire the registered change callback, if any."""
        if self._on_change_callback is not None:
            self._on_change_callback(change_type, document)
