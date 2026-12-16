from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from typing import TYPE_CHECKING

from typing_extensions import deprecated

import papis.config
import papis.logging
from papis.database.base import Database, get_cache_file_path

if TYPE_CHECKING:
    import re
    from collections.abc import Generator

    from papis.document import Document
    from papis.library import Library
    from papis.strings import AnyString

logger = papis.logging.get_logger(__name__)


@contextmanager
def _cache_lock(path: str) -> Generator[None, None, None]:
    """Lock the cache at *path* across processes."""
    with open(f"{path}.lock", "a+b") as fd:
        if sys.platform == "win32":
            import msvcrt
            import time

            if os.fstat(fd.fileno()).st_size == 0:
                fd.write(b"\0")
                fd.flush()

            while True:
                fd.seek(0)
                try:
                    msvcrt.locking(fd.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)

            try:
                yield
            finally:
                fd.seek(0)
                msvcrt.locking(fd.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fd.fileno(), fcntl.LOCK_UN)


def filter_documents(documents: list[Document], search: str = "") -> list[Document]:
    """Filter documents based on the *search* string.

    :param search: a search string that will be parsed by
        :class:`~papis.docmatcher.parse_query`.
    :returns: a list of filtered documents.

    >>> document = papis.document.from_data({'author': 'einstein'})
    >>> len(filter_documents([document], search="einstein")) == 1
    True
    >>> len(filter_documents([document], search="author : ein")) == 1
    True
    >>> len(filter_documents([document], search="title : ein")) == 1
    False

    """
    from papis.docmatcher import make_document_matcher

    match = make_document_matcher(search)
    logger.debug("Filtering %d docs (search '%s').", len(documents), search)

    import sys
    import time

    t_start = time.time()

    # FIXME: find a better solution for this that works for both OSes
    if sys.platform == "win32":
        filtered_docs = [d for d in documents if match(d)]
    else:
        from papis.utils import parmap

        result = parmap(match, documents)
        filtered_docs = [
            d for matched, d in zip(result, documents, strict=True) if matched
        ]

    t_delta = 1000 * (time.time() - t_start)
    logger.debug("Finished querying in %.2fms (%d docs).", t_delta, len(filtered_docs))

    return filtered_docs


@deprecated(
    "'papis.database.cache.match_document' is deprecated and will be removed in "
    "Papis 0.17. This function is no longer used by `papis.docmatcher`."
)
def match_document(
    document: Document,
    search: re.Pattern[str],
    match_format: AnyString | None = None,
    doc_key: str | None = None,
) -> re.Match[str] | None:
    if doc_key is not None:
        match_string = str(document[doc_key])
    else:
        from papis.format import format

        match_format = match_format or papis.config.getformatpattern("match-format")
        match_string = format(match_format, document)

    return search.match(match_string)


class PickleDatabase(Database):
    """A caching database backend for Papis based on :mod:`pickle`."""

    def __init__(self, library: Library | None = None) -> None:
        super().__init__(library)

        self.use_cache = papis.config.getboolean("use-cache")
        self.documents: list[Document] | None = None
        self.initialize()

    def get_backend_name(self) -> str:  # ruff:ignore[unused-self]
        return "papis"

    def get_cache_path(self) -> str:
        return self._get_cache_file_path()

    def get_all_query_string(self) -> str:  # ruff:ignore[unused-self]
        return "."

    def initialize(self) -> None:
        # NOTE: ensure that all the documents are loaded on initialize to match
        # the behaviour of the whoosh backend
        _ = self._get_documents()

    def clear(self) -> None:
        cache_path = self._get_cache_file_path()
        with _cache_lock(cache_path):
            if os.path.exists(cache_path):
                logger.info("Clearing cache at '%s'.", cache_path)
                os.remove(cache_path)

        if self.documents is not None:
            self.documents.clear()
            self.documents = None

    def add(self, document: Document) -> None:
        if not self.use_cache:
            return

        folder = document.get_main_folder()
        if folder is None:
            raise ValueError("Cannot add a document without a main folder to database")

        if not os.path.exists(folder):
            raise ValueError(f"Document folder '{folder}' does not exist")

        from papis.document import describe

        logger.debug("Adding document: '%s'.", describe(document))
        cache_path = self._get_cache_file_path()
        with _cache_lock(cache_path):
            docs = self._load_documents(cache_path, save=False)
            self.maybe_compute_id(document)
            docs.append(document)
            self._write_documents(cache_path, docs)

    def update(self, document: Document) -> None:
        if not self.use_cache:
            return

        from papis.document import describe

        logger.debug("Updating document: '%s'.", describe(document))
        cache_path = self._get_cache_file_path()
        with _cache_lock(cache_path):
            docs = self._load_documents(cache_path, save=False)
            result = self._locate_document(document)
            if not result:
                from papis.exceptions import DocumentFolderNotFound

                raise DocumentFolderNotFound(describe(document))

            index, _ = result[0]
            docs[index] = document
            self._write_documents(cache_path, docs)

    def delete(self, document: Document) -> None:
        if not self.use_cache:
            return

        from papis.document import describe

        logger.debug("Deleting document: '%s'.", describe(document))
        cache_path = self._get_cache_file_path()
        with _cache_lock(cache_path):
            docs = self._load_documents(cache_path, save=False)
            result = self._locate_document(document)
            if not result:
                from papis.exceptions import DocumentFolderNotFound

                raise DocumentFolderNotFound(describe(document))

            index, _ = result[0]
            docs.pop(index)
            self._write_documents(cache_path, docs)

    def query(self, query_string: str) -> list[Document]:
        logger.debug("Querying database for '%s'.", query_string)

        docs = self._get_documents()
        if query_string == self.get_all_query_string():
            return docs

        return filter_documents(docs, query_string)

    def query_dict(self, query: dict[str, str]) -> list[Document]:
        query_string = " ".join(f'{key}:"{val}" ' for key, val in query.items())
        return self.query(query_string)

    def get_all_documents(self) -> list[Document]:
        return self._get_documents()

    def _get_documents(self) -> list[Document]:
        if self.documents is not None:
            return self.documents

        cache_path = self._get_cache_file_path()
        if self.use_cache:
            with _cache_lock(cache_path):
                documents = self._load_documents(cache_path, save=True)
        else:
            documents = self._index_library()

        logger.debug("Loaded %d documents.", len(documents))
        return documents

    def _load_documents(self, cache_path: str, *, save: bool = True) -> list[Document]:
        if self.use_cache and os.path.exists(cache_path):
            logger.debug("Getting documents from cache at '%s'.", cache_path)

            import pickle

            with open(cache_path, "rb") as fd:
                documents: list[Document] = pickle.load(fd)
        else:
            documents = self._index_library()
            if save and self.use_cache and os.path.isdir(self.lib.path):
                self._write_documents(cache_path, documents)

        self.documents = documents
        return documents

    def _index_library(self) -> list[Document]:
        if not self.lib.path:
            self.documents = []
            return self.documents

        if not os.path.exists(self.lib.path):
            logger.error(
                "Library directory '%s' for library '%s' does not exist.",
                self.lib.path,
                self.lib.name,
            )
            self.documents = []
            return self.documents

        if not os.path.isdir(self.lib.path):
            logger.error(
                "Library path '%s' for library '%s' is not a directory.",
                self.lib.path,
                self.lib.name,
            )
            self.documents = []
            return self.documents

        from papis.utils import folders_to_documents, get_folders

        logger.info("Indexing library. This might take a while...")
        folders = get_folders(self.lib.path)
        documents = folders_to_documents(folders)
        self.documents = documents

        from papis.id import ID_KEY_NAME

        logger.debug("Computing '%s' for each document.", ID_KEY_NAME)

        for doc in documents:
            self.maybe_compute_id(doc)

        return documents

    def _save_documents(self) -> None:
        docs = self._get_documents()

        cache_path = self._get_cache_file_path()
        with _cache_lock(cache_path):
            self._write_documents(cache_path, docs)

    @staticmethod
    def _write_documents(cache_path: str, docs: list[Document]) -> None:
        logger.debug("Saving %d documents.", len(docs))

        import pickle
        import tempfile

        dirname = os.path.dirname(cache_path) or os.curdir
        basename = os.path.basename(cache_path)
        fd, tmp_path = tempfile.mkstemp(
            dir=dirname, prefix=f".{basename}.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "wb") as fp:
                pickle.dump(docs, fp)
                fp.flush()
                os.fsync(fp.fileno())

            os.replace(tmp_path, cache_path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def _get_cache_file_path(self) -> str:
        return get_cache_file_path(self.lib.path)

    def _locate_document(self, document: Document) -> list[tuple[int, Document]]:
        from papis.id import ID_KEY_NAME

        # FIXME: Why are we iterating twice over the documents here?
        # first try to match by ID
        result = [
            (i, doc)
            for i, doc in enumerate(self._get_documents())
            if doc[ID_KEY_NAME] == document[ID_KEY_NAME]
        ]
        if result:
            return result

        # if no documents match, try matching by main folder
        result = [
            (i, doc)
            for i, doc in enumerate(self._get_documents())
            if doc.get_main_folder() == document.get_main_folder()
        ]
        if result:
            return result

        # otherwise, we error
        from papis.document import describe

        raise ValueError(
            f"Document could not be found in the library '{self.lib.name}': "
            f"'{describe(document)}'"
        )
