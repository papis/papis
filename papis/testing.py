from __future__ import annotations

import os
import random
import tempfile
from typing import TYPE_CHECKING, Any, ClassVar

import click
import click.testing
import httpx2
import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from types import TracebackType

    from _pytest.config import Config
    from _pytest.config.argparsing import Parser
    from _pytest.fixtures import SubRequest
    from starlette.testclient import TestClient

    from papis.sources.handler import (
        FileReference,
        Followup,
        LookupInput,
        SearchInput,
        SearchOutput,
        SourceHandler,
    )

PAPIS_UPDATE_RESOURCES = os.environ.get("PAPIS_UPDATE_RESOURCES", "none").lower()
if PAPIS_UPDATE_RESOURCES not in {"none", "remote", "local", "both"}:
    raise ValueError("unsupported value of 'PAPIS_UPDATE_RESOURCES'")


def create_random_file(
    filetype: str | None = None,
    prefix: str | None = None,
    suffix: str | None = None,
    dir: str | None = None,
) -> str:
    """Create a random file with the correct magic signature.

    This function creates random empty files that can be used for testing. It
    supports creating PDF, EPUB, DjVu or simple text files. These are
    constructed in such a way that they are recognized by
    :func:`papis.filetype.guess_content_extension`.

    :arg filetype: the desired filetype of the result, which can be one of
        ``("pdf", "epub", "djvu", "text")``.
    :arg prefix: a prefix passed to :func:`tempfile.NamedTemporaryFile`.
    :arg suffix: a suffix passed to :func:`tempfile.NamedTemporaryFile`.
    :arg dir: a base directory passed to :func:`tempfile.NamedTemporaryFile`.
    """
    if filetype is None:
        filetype = random.choice(["pdf", "epub", "djvu"])

    import uuid

    text = uuid.uuid4().hex

    # NOTE: these are chosen to match using 'filetype.guess' and are not valid
    # files otherwise
    filetype = filetype.lower()
    if filetype == "pdf":
        buf = f"%PDF-1.5\n% nonce={text}".encode()
        suffix = ".pdf" if suffix is None else suffix
    elif filetype == "epub":
        # FIXME: add some randomness to generated file
        buf = bytes(
            [0x50, 0x4B, 0x3, 0x4]
            + [0x00 for i in range(26)]
            + [
                0x6D,
                0x69,
                0x6D,
                0x65,
                0x74,
                0x79,
                0x70,
                0x65,
                0x61,
                0x70,
                0x70,
                0x6C,
                0x69,
                0x63,
                0x61,
                0x74,
                0x69,
                0x6F,
                0x6E,
                0x2F,
                0x65,
                0x70,
                0x75,
                0x62,
                0x2B,
                0x7A,
                0x69,
                0x70,
            ]
            + [0x00 for i in range(1)]
        )
        suffix = ".epub" if suffix is None else suffix
    elif filetype == "djvu":
        # FIXME: add some randomness to generated file
        buf = bytes([
            0x41,
            0x54,
            0x26,
            0x54,
            0x46,
            0x4F,
            0x52,
            0x4D,
            0x00,
            0x00,
            0x00,
            0x00,
            0x44,
            0x4A,
            0x56,
            0x4D,
        ])
        suffix = ".djvu" if suffix is None else suffix
    elif filetype == "text":
        buf = f"papis-test-file-contents-{text}".encode()
    else:
        raise ValueError(f"Unknown file type: '{filetype}'")

    with tempfile.NamedTemporaryFile(
        dir=dir, suffix=suffix, prefix=prefix, delete=False
    ) as fd:
        fd.write(buf)

    return fd.name


PAPIS_TEST_DOCUMENTS: tuple[dict[str, Any], ...] = (
    {
        "author": "doc without files",
        "title": "Title of doc without files",
        "year": 1093,
        "_test_files": 0,
    },
    {
        "author": "J. Krishnamurti",
        "title": "Freedom from the known",
        "year": 2009,
        "tags": ["tag1", 1234],
        "_test_files": 1,
    },
    {
        "author": "K. Popper",
        "doi": "10.1021/ct5004252",
        "title": "The open society",
        "volume": "I",
        "_test_files": 0,
    },
    {
        "type": "article",
        "author": "Turing, A. M.",
        "doi": "10.1112/plms/s2-42.1.230",
        "issue": "1",
        "journal": "Proceedings of the London Mathematical Society",
        "note": "First turing machine paper foundation of cs",
        "pages": "230--265",
        "title": "On Computable Numbers with an Application to the Entscheidungsproblem",  # ruff:ignore[line-too-long]
        "url": "https://api.wiley.com/onlinelibrary/tdm/v1/articles/10.1112%2Fplms%2Fs2-42.1.230",
        "volume": "s2-42",
        "year": 1937,
        "_test_files": 2,
    },
    {
        "author": "test_author",
        "title": "Test Document 1 (wRkdff)",
        "year": 2019,
        "_test_files": 1,
    },
    {
        "author": "test_author",
        "title": "Test Document 2 (ZD9QRz)",
        "year": 2019,
        "_test_files": 1,
    },
    {
        "address": "Scranton, PA, USA",
        "author": "Scott, Michael",
        "author_list": [{"family": "Scott", "given": "Michael"}],
        "booktitle": "Humor in the Workplace",
        "editor_list": [
            {"family": "Halpert", "given": "Jim"},
            {"family": "Beesly", "given": "Pam"},
        ],
        "pages": "56-71",
        "publisher": "Scranton Publishing",
        "ref": "scott2008that",
        "title": "That is What She Said. The Art of Office Banter",
        "type": "incollection",
        "year": "2008",
        "_test_files": 1,
    },
    {
        "address": "Scranton, PA, USA",
        "author": "Schrute, Dwight K.",
        "booktitle": "Beets: The Ultimate Guide to Beet Farming",
        "editor": "Martin, Angela",
        "pages": "15-30",
        "publisher": "Schrute Farms Publishing",
        "ref": "schrute2020beet",
        "title": "Beet Identity. Unraveling the Mysteries of Schrute Farms Secret Crop",
        "type": "incollection",
        "year": "2020",
        "_test_files": 1,
    },
)


def populate_library(libdir: str, filetype: str | None = None) -> None:
    """Add temporary documents with random files into the folder *libdir*.

    :arg libdir: an existing empty library directory.
    """
    from papis.document import Document
    from papis.id import ID_KEY_NAME, compute_an_id

    for i, data in enumerate(PAPIS_TEST_DOCUMENTS):
        doc_data = data.copy()

        folder_path = os.path.join(libdir, f"test_doc_{i}")
        os.makedirs(folder_path)

        # add files
        num_test_files = int(str(doc_data.pop("_test_files")))
        if num_test_files:
            doc_data["files"] = [
                os.path.basename(create_random_file(filetype, dir=folder_path))
                for _ in range(num_test_files)
            ]

        # create document
        doc = Document(folder_path, doc_data)
        doc[ID_KEY_NAME] = compute_an_id(doc)
        doc.save()


def generate_random_bibtex_entry(bibtype: str | None = None) -> str:
    from papis.bibtex import (
        bibtex_standard_keys,
        bibtex_standard_types,
        bibtex_type_required_keys,
        bibtex_type_required_keys_aliases,
    )

    if bibtype is None:
        bibtype = random.choice(list(bibtex_standard_types))

    if bibtype not in bibtex_type_required_keys:
        bibtype = bibtex_type_required_keys_aliases.get(bibtype, bibtype)

    if bibtype not in bibtex_type_required_keys:
        raise ValueError(f"unknown BibTeX entry type: '{bibtype}'")

    from papis.document import get_document_field_types

    field_types = get_document_field_types()

    import string

    def generate_word(size: int | None = None) -> str:
        if size is None:
            size = random.randint(3, 12)

        return "".join(random.choices(string.ascii_lowercase, k=size)).capitalize()

    def generate_value(key: str) -> Any:
        cls = field_types.get(key, str)

        if cls is str:
            if key == "author":
                return " and ".join(
                    f"{generate_word()} {generate_word()}"
                    for _ in range(random.randint(1, 5))
                )
            else:
                return " ".join(generate_word() for _ in range(random.randint(1, 15)))
        elif cls is int:
            return random.randint(1870, 2025)
        elif cls is list:
            return [generate_word() for _ in range(random.randint(2, 10))]
        else:
            raise TypeError(f"unsupported key type: {cls}")

    data = {
        "type": bibtype,
        "ref": generate_word(16),
    }

    # add some required keys
    required_keys = bibtex_type_required_keys[bibtype]
    for keys in required_keys:
        key = random.choice(list(keys))
        if key in data:
            continue

        data[key] = generate_value(key)

    # add some optional keys
    k = random.randint(3, 10)
    for key in random.choices(list(bibtex_standard_keys), k=k):
        if key in data:
            continue

        data[key] = generate_value(key)

    from papis.document import from_data

    doc = from_data(data)

    from papis.exporters.bibtex import to_bibtex

    return to_bibtex(
        doc, bibtex_unicode=True, bibtex_journal_key="journal", bibtex_export_file=False
    )


class TemporaryConfiguration:
    """A context manager used to create a temporary papis configuration.

    This configuration is created in a temporary directory and all the required
    paths are set to point to that directory (e.g. ``XDG_CONFIG_HOME`` and
    ``XDG_CACHE_HOME``). This is meant to be used by tests to create a default
    environment in which to run.

    It can be used in the standard way as:

    .. code:: python

        # Set the configuration option `picktool`
        papis.config.set("picktool", "fzf")

        with TemporaryConfiguration() as config:
            # In this block, it is back to its default value
            value = papis.config.get("picktool")
            assert value == "papis"
    """

    #: Name of the default library
    libname: ClassVar[str] = "test"

    def __init__(
        self,
        prefix: str = "papis-test-",
        settings: dict[str, Any] | None = None,
        overwrite: bool = False,
    ) -> None:
        #: A set of settings to be added to the configuration on creation
        self.settings: dict[str, Any] | None = settings
        #: If *True*, any configuration settings are overwritten by *settings*.
        self.overwrite: bool = overwrite

        #: When entering the context manager, this will contain the directory of
        #: a temporary library to run tests on. The library is unpopulated by default
        self.libdir: str = ""
        #: When entering the context manager, this will contain the config
        #: directory used by Papis.
        self.configdir: str = ""
        #: When entering the context manager, this will contain the config
        #: file used by Papis.
        self.configfile: str = ""

        #: Prefix for the temporary directory created for the test.
        self.prefix = prefix

        self._tmpdir: tempfile.TemporaryDirectory[str] | None = None
        self._monkeypatch: pytest.MonkeyPatch | None = None

    @property
    def tmpdir(self) -> str:
        """Base temporary directory name."""
        assert self._tmpdir
        return self._tmpdir.name

    def create_random_file(
        self,
        filetype: str | None = None,
        prefix: str | None = None,
        suffix: str | None = None,
    ) -> str:
        """Create a random file in the :attr:`tmpdir` using `create_random_file`."""
        return create_random_file(
            filetype, suffix=suffix, prefix=prefix, dir=self.tmpdir
        )

    def __enter__(self) -> TemporaryConfiguration:
        if self._tmpdir is not None:
            raise ValueError(f"'{type(self).__name__}' cannot be nested")

        # create directories and files
        self._monkeypatch = pytest.MonkeyPatch()
        self._tmpdir = tempfile.TemporaryDirectory(prefix=self.prefix)

        self.libdir = os.path.join(self.tmpdir, "lib")
        self.configdir = os.path.join(self.tmpdir, "papis")
        self.configfile = os.path.join(self.configdir, "config")
        self.configscripts = os.path.join(self.configdir, "scripts")

        os.makedirs(self.libdir)
        os.makedirs(self.configdir)
        os.makedirs(self.configscripts)

        # load settings
        import papis.config

        database_backend = os.environ.get("PAPIS_DATABASE_BACKEND", "papis")
        # FIXME: there should be a way to get the query string without fully
        # initializing the whole database (which can be quite expensive)
        default_query_string = {
            "papis": ".",
            "whoosh": "*",
            "sqlite": "*",
        }.get(database_backend, "papis")

        settings = {
            self.libname: {"dir": papis.config.escape_interp(self.libdir)},
            "settings": {
                "default-library": self.libname,
                "database-backend": database_backend,
                "default-query-string": default_query_string,
            },
        }

        if self.settings is not None:
            if self.overwrite:
                settings = self.settings
            else:
                settings["settings"].update(self.settings)

        # NOTE: set variables to overwrite platformdirs
        self._monkeypatch.setenv("PAPIS_CONFIG_DIR", self.configdir)
        self._monkeypatch.setenv("PAPIS_CACHE_DIR", self.configdir)

        # NOTE: set XDG variables so that old path still works
        self._monkeypatch.setenv("XDG_CONFIG_HOME", self.tmpdir)
        self._monkeypatch.setenv("XDG_CACHE_HOME", self.tmpdir)

        # write settings
        import configparser

        with open(self.configfile, "w", encoding="utf-8") as fd:
            config = configparser.ConfigParser()
            config.read_dict(settings)
            config.write(fd)

        # monkeypatch globals
        import papis.format

        self._monkeypatch.setattr(papis.format, "FORMATTER_CACHE", {})

        import papis.database

        self._monkeypatch.setattr(papis.database, "DATABASES", {})
        # FIXME: may need to also add the following:
        #   * reset papis.bibtex globals

        # reload configuration
        papis.config.set_config_file(self.configfile)
        papis.config.reset_configuration()

        assert papis.config.get("default-library")
        assert papis.config.get_config_folder() == self.configdir
        assert papis.config.get_config_file() == self.configfile

        from papis.config import _get_deprecated_config_folder

        assert _get_deprecated_config_folder() == self.configdir

        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        # NOTE: ensure that all databases are closed and files removed
        from papis.database import DATABASES

        for db in DATABASES.values():
            db.clear()

        # NOTE: the databases above are still bound to the (now deleted) library, so
        # drop them from the cache as well.
        DATABASES.clear()

        # NOTE: remove any handlers and reset the logger level
        import logging

        papis_logger = logging.getLogger("papis")
        for handler in papis_logger.handlers[:]:
            papis_logger.removeHandler(handler)
        papis_logger.setLevel(logging.NOTSET)

        # cleanup
        if self._monkeypatch:
            self._monkeypatch.undo()
        if self._tmpdir:
            self._tmpdir.cleanup()

        # reset variables
        self._tmpdir = None
        self.libdir = ""
        self.configdir = ""
        self.configfile = ""


class TemporaryLibrary(TemporaryConfiguration):
    """A context manager used to create a temporary papis configuration with a
    library.

    This extends :class:`TemporaryConfiguration` with more support for creating
    and maintaining a temporary library. This can be used by tests that
    specifically require handling documents in a library.
    """

    def __init__(
        self,
        settings: dict[str, Any] | None = None,
        use_git: bool = False,
        populate: bool = True,
        filetype: str | None = None,
    ) -> None:
        super().__init__(settings=settings)

        #: If *True*, a git repository is created in the library directory.
        self.use_git = use_git
        #: If *True*, the library is prepopulated with a set of documents that
        #: contain random files and keys, which can be used for testing.
        self.populate = populate
        #: The file type that should be generated for the documents in the library.
        #: If *None*, each document gets a random choice between the supported values.
        self.filetype = filetype

    def __enter__(self) -> TemporaryLibrary:
        super().__enter__()

        # initialize library
        from papis.library import Library

        lib = Library(self.libname, self.libdir)

        import papis.config

        papis.config.set("default-library", self.libname)
        papis.config.set_lib(lib)

        # populate library
        if self.populate:
            populate_library(self.libdir, filetype=self.filetype)

        if self.use_git:
            from papis.utils import run

            # make sure to initialize a git repository for the library
            run(["git", "init", "-b", "main"], cwd=self.libdir)
            run(["git", "config", "user.name", "papis"], cwd=self.libdir)
            run(["git", "config", "user.email", "papis@example.com"], cwd=self.libdir)

            if self.populate:
                run(["git", "add", "."], cwd=self.libdir)
                run(["git", "commit", "-m", "Initial commit"], cwd=self.libdir)

        return self


class PapisRunner(click.testing.CliRunner):
    """A wrapper around :class:`click.testing.CliRunner`."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

        # NOTE: click v8.2.0 removed mix_stderr, which was True by default before.
        # This should have the streams not mix in all versions, hopefully.
        if hasattr(self, "mix_stderr") and "mix_stderr" not in kwargs:
            self.mix_stderr = False

    # NOTE: this is meant to work on multiple versions of click, so don't be
    # inclined to improve the signature to better match upstream for now.
    def invoke(  # ty: ignore[incompatible-method-override]
        self,
        cli: click.Command,
        args: str | Sequence[str] | None = None,
        **kwargs: Any,
    ) -> click.testing.Result:
        """A simple wrapper around the :meth:`click.testing.CliRunner.invoke`
        method that does not catch exceptions by default.
        """

        if "catch_exceptions" not in kwargs:
            kwargs["catch_exceptions"] = False

        return super().invoke(cli, args, **kwargs)


class ResourceCache:
    """A class that handles retrieving local and remote resources for tests from
    default folders.

    This class mainly exists to test importers and downloaders that require
    getting a remote resource and testing it against results of the papis
    converters.

    It can be controlled by the ``PAPIS_UPDATE_RESOURCES`` environment variable,
    which takes the values:

    * ``"none"``: no resources are downloaded or updated (default).
    * ``"remote"``: remote resources are downloaded and the on-disk files are
      updated (used in :meth:`get_remote_resource`).
    * ``"local"``: local resources are updated with the results of the papis
      conversion (used in :meth:`get_local_resource`).
    * ``"both"``: both local and remote resources are updated.

    Resources can then be retrieved as:

    .. code:: python

        # Call some function that retrieves and converts remote data
        local = papis.arxiv.get_data(...)

        # Check that the expected cached resource matches the result
        expected_local = cache.get_local_resource("resources/test.json", local)
        assert local == expected_local
    """

    def __init__(self, cachedir: str) -> None:
        from papis.utils import get_session

        #: The location of the resource directory.
        self.cachedir = os.path.abspath(cachedir)
        if not os.path.exists(self.cachedir):
            raise ValueError(f"Cache directory does not exist: {self.cachedir}")

        #: A :class:`requests.Session` used to download remote resources.
        self.session = get_session()

    def get_remote_resource(
        self,
        filename: str,
        url: str,
        force: bool = False,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        cookies: dict[str, str] | None = None,
    ) -> bytes:
        """Retrieve a remote resource from the resource cache.

        If *force* is *True*, the *filename* does not exist or
        ``PAPIS_UPDATE_RESOURCES`` is set to ``("remote", "both")``, then the
        resource is downloaded from the remote location at *url*. Otherwise, it
        is retrieved from the locally cached version at *filename*.

        :arg filename: a file where to store the remote resource.
        :arg url: a remote URL from which to retrieve the resource.
        :arg force: if *True*, force updating the resource cached at *filename*.
        :arg params: additional params passed to :func:`requests.get`.
        :arg headers: additional headers passed to :func:`requests.get`.
        :arg cookies: additional cookies passed to :func:`requests.get`.
        """
        filename = os.path.join(self.cachedir, filename)

        force = force or not os.path.exists(filename)
        if force or PAPIS_UPDATE_RESOURCES in {"remote", "both"}:
            if headers is None:
                headers = {}

            response = self.session.get(
                url, params=params, headers=headers, cookies=cookies
            )

            with open(filename, "w", encoding="utf-8") as f:
                f.write(response.content.decode())

        with open(filename, encoding="utf-8") as f:
            return f.read().encode()

    def get_local_resource(self, filename: str, data: Any, force: bool = False) -> Any:
        """Retrieve a local resource from the resource cache.

        If *force* is *True*, the *filename* does not exist or
        ``PAPIS_UPDATE_RESOURCES`` is set to ``("local", "both")``, then the
        local resource is updated using *data*. Otherwise, it is retrieved from
        the locally cached version at *filename*.

        :arg filename: a file where to store the local resource.
        :arg data: data that should be retrieve from the resource.
        :arg force: if *True*, force updating the resource cached at *filename*.
        """
        filename = os.path.join(self.cachedir, filename)
        _, ext = os.path.splitext(filename)

        import json

        import yaml

        force = force or not os.path.exists(filename)
        if force or PAPIS_UPDATE_RESOURCES in {"local", "both"}:
            assert data is not None
            with open(filename, "w", encoding="utf-8") as f:
                if ext == ".json":
                    json.dump(
                        data,
                        f,
                        indent=2,
                        sort_keys=True,
                        ensure_ascii=False,
                    )
                elif ext in {".yml", ".yaml"}:
                    yaml.dump(
                        data,
                        f,
                        indent=2,
                        sort_keys=True,
                    )
                else:
                    raise ValueError(f"Unknown file extension: '{ext}'")

        with open(filename, encoding="utf-8") as f:
            if ext == ".json":
                return json.load(f)
            elif ext in {".yml", ".yaml"}:
                from papis.yaml import yaml_to_data

                return yaml_to_data(filename)
            else:
                raise ValueError(f"Unknown file extension: '{ext}'")


def _make_source_handler(
    name: str,
    *,
    priority: int = 5,
    **class_attrs: Any,
) -> type[SourceHandler]:
    """Build a fake handler from *class_attrs*.

    The default lookup declines to match, so attaching ``search`` or ``parse`` through
    *class_attrs* gets exactly that capability without also supporting lookup.
    """
    from papis.sources.handler import LookupOutput, SourceHandler

    def match_for_lookup(
        cls: type[SourceHandler], evidence: LookupInput
    ) -> SourceHandler | None:
        return None

    def lookup(self: SourceHandler, evidence: LookupInput) -> LookupOutput:
        return LookupOutput()

    return type(
        "FakeHandler",
        (SourceHandler,),
        {
            "name": name,
            "priority": priority,
            "match_for_lookup": classmethod(match_for_lookup),
            "lookup": lookup,
            **class_attrs,
        },
    )


def make_lookup_handler(
    name: str,
    *,
    priority: int = 5,
    match_result: bool = True,
    document: dict[str, Any] | None = None,
    files: Sequence[str | FileReference] | None = None,
    followup: Followup | None = None,
    message: str | None = None,
    match_exc: Exception | None = None,
    lookup_exc: Exception | None = None,
    returns_none: bool = False,
    **class_attrs: Any,
) -> type[SourceHandler]:
    """A fake handler with a lookup answer fixed by the arguments.

    Entries in *files* that are plain paths are wrapped in a ``FileReference``.
    """
    from papis.sources.handler import FileReference, LookupOutput

    def match_for_lookup(
        cls: type[SourceHandler], evidence: LookupInput
    ) -> SourceHandler | None:
        if match_exc is not None:
            raise match_exc
        return cls() if match_result else None

    def lookup(self: SourceHandler, evidence: LookupInput) -> LookupOutput | None:
        if lookup_exc is not None:
            raise lookup_exc
        if returns_none:
            return None
        return LookupOutput(
            document=document,
            files=[
                file if isinstance(file, FileReference) else FileReference(path=file)
                for file in (files or [])
            ],
            followup=followup,
            message=message,
        )

    return _make_source_handler(
        name,
        priority=priority,
        match_for_lookup=classmethod(match_for_lookup),
        lookup=lookup,
        **class_attrs,
    )


def make_search_handler(
    name: str,
    *,
    search_fields: tuple[str, ...] = ("author", "title"),
    documents: list[dict[str, Any]]
    | Callable[[SearchInput, int], list[dict[str, Any]]]
    | None = None,
    search_exc: Exception | None = None,
    priority: int = 5,
    on_search: Callable[[SearchInput, int], None] | None = None,
    returns_none: bool = False,
) -> type[SourceHandler]:
    """A fake handler with a search answer fixed by the arguments.

    *documents* is the result list, or a callable receiving the query and
    ``max_results`` when the query should shape the result. *on_search*
    observes those arguments without touching the result, for tests about the
    plumbing (e.g. that ``max_results`` is passed through) rather than the data.
    *returns_none* models a handler that breaks its contract and returns `None`.
    """
    from papis.sources.handler import SearchOutput

    def search_impl(
        cls: type[SourceHandler], query: SearchInput, *, max_results: int
    ) -> SearchOutput | None:
        if search_exc is not None:
            raise search_exc
        if on_search is not None:
            on_search(query, max_results)
        if returns_none:
            return None

        if documents is None:
            return SearchOutput(documents=[{"title": name}])
        if isinstance(documents, list):
            return SearchOutput(documents=documents)
        return SearchOutput(documents=documents(query, max_results))

    return _make_source_handler(
        name,
        priority=priority,
        search_fields=search_fields,
        search=classmethod(search_impl),
    )


def make_parse_handler(
    name: str,
    *,
    documents: list[dict[str, Any]] | None = None,
    message: str | None = None,
    parse_exc: Exception | None = None,
    priority: int = 5,
    returns_none: bool = False,
) -> type[SourceHandler]:
    """A fake handler with a parse answer fixed by the arguments.

    *returns_none* models content the handler cannot process.
    """
    from papis.sources.handler import ParseOutput

    def parse_impl(cls: type[SourceHandler], content: str) -> ParseOutput | None:
        if parse_exc is not None:
            raise parse_exc
        if returns_none:
            return None
        return ParseOutput(
            documents=[{"title": name}] if documents is None else documents,
            message=message,
        )

    return _make_source_handler(name, priority=priority, parse=classmethod(parse_impl))


@pytest.fixture(autouse=True)
def _doctest_tmp_config(request: SubRequest) -> Iterator[None]:
    """A fixture for doctests to ensure that they run in a clean environment.

    This fixture is enabled automatically for all doctests using the
    ``--papis-tmp-doctests`` command-line flag.
    """
    # NOTE: taken from https://stackoverflow.com/a/46991331
    doctest_plugin = request.config.pluginmanager.getplugin("doctest")

    # NOTE: this should only run for papis doctests
    if isinstance(
        request.node, doctest_plugin.DoctestItem
    ) and request.config.getoption("--papis-tmp-doctests"):
        with TemporaryConfiguration():
            yield
    else:
        yield


@pytest.fixture(scope="function")
def tmp_config(request: SubRequest) -> Iterator[TemporaryConfiguration]:
    """A fixture that creates a :class:`TemporaryConfiguration`.

    Additional keyword arguments can be passed using the ``config_setup`` marker:

    .. code:: python

        @pytest.mark.config_setup(overwrite=True)
        def test_me(tmp_config: TemporaryConfiguration) -> None:
            ...
    """
    # NOTE: using markers to pass arguments to fixtures as defined in
    #   https://docs.pytest.org/en/latest/how-to/fixtures.html#using-markers-to-pass-data-to-fixtures
    marker = request.node.get_closest_marker("config_setup")
    kwargs = marker.kwargs if marker else {}

    # NOTE: support indirect fixture parametrizations that overwrite markers
    #   https://docs.pytest.org/en/latest/example/parametrize.html#apply-indirect-on-particular-arguments
    kwargs.update(getattr(request, "param", {}))

    with TemporaryConfiguration(**kwargs) as config:
        yield config


@pytest.fixture(scope="function")
def tmp_library(request: SubRequest) -> Iterator[TemporaryLibrary]:
    """A fixture that creates a :class:`TemporaryLibrary`.

    Additional keyword arguments can be passed using the ``library_setup`` marker:

    .. code:: python

        @pytest.mark.library_setup(use_git=False)
        def test_me(tmp_library: TemporaryLibrary) -> None:
            ...
    """
    marker = request.node.get_closest_marker("library_setup")
    kwargs = marker.kwargs if marker else {}

    # NOTE: support indirect fixture parametrizations that overwrite markers
    kwargs.update(getattr(request, "param", {}))

    with TemporaryLibrary(**kwargs) as lib:
        yield lib


@pytest.fixture(scope="function")
def resource_cache(request: SubRequest) -> ResourceCache:
    """A fixture that creates a :class:`ResourceCache`.

    Additional keyword arguments can be passed using the ``resource_setup`` marker

    .. code:: python

        @pytest.mark.resource_setup(cachedir="resources")
        def test_me(resource_cache: ResourceCache) -> None:
            ...
    """
    marker = request.node.get_closest_marker("resource_setup")
    kwargs = marker.kwargs if marker else {"cachedir": "resources"}

    cachedir = kwargs.get("cachedir")
    if cachedir is not None:
        # NOTE: ensure that the resource folder is relative to the file
        dirname = os.path.dirname(request.path)
        kwargs["cachedir"] = os.path.join(dirname, cachedir)

    return ResourceCache(**kwargs)


@pytest.fixture
def handler_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., None]:
    """Return a factory that installs exactly the given handler classes.

    The registry's discovery is replaced, so that the given classes are what
    discovery "finds", in the given order. The classes themselves come from
    :func:`make_lookup_handler` and friends.

    .. code:: python

        def test_me(handler_registry: Callable[..., None]) -> None:
            handler_registry(make_lookup_handler("fake", document={"title": "T"}))
    """

    def _install(*classes: type[SourceHandler]) -> None:
        import papis.sources.handler as handler_module

        monkeypatch.setattr(
            handler_module,
            "discover_handlers",
            lambda: {cls.name: cls for cls in classes},
        )
        monkeypatch.setattr(
            handler_module, "registry", handler_module.HandlerRegistry()
        )

    return _install


@pytest.fixture
def client_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., None]:
    """Return a factory that installs exactly the given client source handlers."""

    def _install(*classes: type[SourceHandler]) -> None:
        import papis.sources.client as client_module

        monkeypatch.setattr(client_module, "CLIENT_HANDLERS", list(classes))

    return _install


class _TestClientTransport(httpx2.BaseTransport):
    """An httpx2 transport that routes requests through Starlette's TestClient."""

    def __init__(self, tc: TestClient) -> None:
        self._tc = tc

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        # The server's ``_library_context`` dependency calls
        # ``papis.config.set_lib_from_name()`` as a side effect.  Without
        # save/restore, the library would leak between tests.
        import papis.config

        saved_lib = papis.config.get_lib_name()
        try:
            response = self._tc.request(
                request.method,
                str(request.url),
                content=request.read(),
                headers=dict(request.headers.items()),
            )
        finally:
            if saved_lib:
                papis.config.set_lib_from_name(saved_lib)
        return httpx2.Response(
            response.status_code,
            headers=dict(response.headers.items()),
            content=response.content,
            request=request,
        )


@pytest.fixture(autouse=True)
def _api_test_client() -> Iterator[None]:
    """Route all API calls through Starlette's TestClient."""
    from starlette.testclient import TestClient

    from papis.server.app import app

    # Seed the EventBroker on app state (lifespan doesn't run with TestClient)
    from papis.server.events import EventBroker

    if not hasattr(app.state, "broker"):
        app.state.broker = EventBroker()

    import papis.client

    tc = TestClient(app, raise_server_exceptions=False)

    old_transport = papis.client.default_client._transport
    papis.client.default_client._transport = _TestClientTransport(tc)

    yield

    papis.client.default_client._transport = old_transport


def pytest_addoption(parser: Parser) -> None:
    parser.addoption(
        "--papis-enable-logging",
        action="store_true",
        help="Enable logging while running tests",
    )
    parser.addoption(
        "--papis-tmp-doctests",
        action="store_true",
        help="Use a temporary configuration file for doctests",
    )
    parser.addoption(
        "--papis-tmp-xdg-home",
        action="store_true",
        help="Set XDG_CONFIG_HOME to a temporary directory",
    )


def pytest_configure(config: Config) -> None:
    if config.getoption("--papis-tmp-xdg-home"):
        # NOTE: some Papis modules call papis.config even before the tests have
        # a chance to construct a TemporaryConfiguration. We set XDG_CONFIG_HOME
        # here first to avoid them picking up any sort of user configuration.
        os.environ["XDG_CONFIG_HOME"] = tempfile.gettempdir()

    if config.getoption("--papis-enable-logging"):
        import papis.logging

        papis.logging.setup()

    config.addinivalue_line(
        "markers",
        "config_setup(**kwargs): pass kwargs to TemporaryConfiguration initialization",
    )
    config.addinivalue_line(
        "markers",
        "library_setup(**kwargs): pass kwargs to TemporaryLibrary initialization",
    )
    config.addinivalue_line(
        "markers",
        "resource_setup(**kwargs): pass kwargs to ResourceCache initialization",
    )
