"""
Public API for Papis.

These functions are intended to be used in user scripts and Papis extensions. They are
divided into 3 sections: Local functions (that do not touch the Papis server), API
client functions, and convenience functions (that build on the API client functions).
"""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING, Any, TypeVar

import papis.config
import papis.logging
from papis import client

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from papis.document import Document, DocumentLike
    from papis.server.models import DocumentResponse

logger = papis.logging.get_logger(__name__)

T = TypeVar("T")
D = TypeVar("D", bound="DocumentLike")


# ---------------------------------------------------------------------------
# Local operations
# ---------------------------------------------------------------------------


def get_lib_name() -> str:
    """
    Get current library.

    It retrieves the library from the environment variable ``PAPIS_LIB``, the
    command-line arguments passed by the user, or the configuration files
    (in this order of precedence).

    :returns: the name of the library.

    >>> get_lib_name() is not None
    True
    """
    return papis.config.get_lib_name()


def set_lib_from_name(library: str) -> None:
    """
    Set current library.

    It sets the library from the environment variable ``PAPIS_LIB``, the
    command-line arguments passed by the user, or the configuration files
    (in this order of precedence).

    :param library: name of a library (as defined in the configuration files)
        or a path to an existing library.
    """
    papis.config.set_lib_from_name(library)


def pick_doc(documents: Sequence[D]) -> list[D]:
    """
    Pick a subset of documents from the given *documents*.

    :param documents: a sequence of documents.
    :returns: the subset of *documents* selected by the user.
    """
    from papis.pick import pick_doc as _pick_doc

    return _pick_doc(documents)


def pick(
    items: Sequence[T],
    default_index: int = 0,
    header_filter: Callable[[T], str] | None = None,
    match_filter: Callable[[T], str] | None = None,
) -> Sequence[T]:
    """
    Pick a subset of items from the given *items*.

    :param items: a sequence of items.
    :param default_index: index used when no explicit item is picked.
    :param header_filter: a callable to stringify the given item for display.
    :param match_filter: a callable to stringify the given item for display.
    :returns: the subset of *items* selected by the user.
    """
    from papis.pick import pick as _pick

    if header_filter is None:
        header_filter = str

    if match_filter is None:
        match_filter = str

    return _pick(
        items,
        default_index=default_index,
        header_filter=header_filter,
        match_filter=match_filter,
    )


def open_file(file_path: str, wait: bool = True) -> None:
    """
    Open the given file using the configured ``opentool``.

    :param file_path: a path to a file.
    :param wait: if *True*, wait for the completion of the opener program
        before continuing execution (blocking behavior).
    """

    from papis.utils import open_file as _open_file

    _open_file(file_path, wait=wait)


def open_dir(dir_path: str, wait: bool = True) -> None:
    """
    Open the given directory using the configured ``file-browser``.

    :param dir_path: a path to a folder.
    :param wait: if *True*, wait for the completion of the opener program
        before continuing execution (blocking behavior).
    """

    from papis.utils import general_open

    general_open(dir_path, "file-browser", wait=wait)


def edit_document(
    data: dict[str, Any],
    wait: bool = True,
) -> dict[str, Any]:
    """Edit document metadata in the configured editor (YAML format).

    Serializes *data* to a temporary YAML file, opens it in the configured
    ``editor``, and returns the parsed result when the editor closes.

    :param data: document metadata to edit.
    :param wait: if *True*, block until the editor process exits.

    :raises subprocess.CalledProcessError: if the editor exits with a non-zero
        exit code (only possible when *wait* is *True*).
    :returns: the parsed YAML from the edited file, or ``{}`` if the file
        was cleared.
    """
    import os
    import tempfile

    from papis.utils import general_open
    from papis.yaml import data_to_yaml, yaml_to_data

    with tempfile.TemporaryDirectory() as tmpdir:
        yaml_path = os.path.join(tmpdir, papis.config.getstring("info-name"))
        data_to_yaml(yaml_path, data)

        general_open(yaml_path, "editor", wait=wait)

        return yaml_to_data(yaml_path) or {}


def get_papis_id_from_folder(folder_path: str) -> str:
    """Read the ``papis_id`` from a document folder's ``info.yaml``.

    :param folder_path: an absolute path to a document folder.
    :returns: the ``papis_id`` value from the info file.
    :raises FileNotFoundError: if the folder or its info file is missing.
    :raises ValueError: if the info file has no ``papis_id`` key.
    """
    import os

    import yaml

    from papis.id import ID_KEY_NAME

    info_name = papis.config.getstring("info-name")
    info_path = os.path.join(folder_path, info_name)

    if not os.path.isfile(info_path):
        raise FileNotFoundError(f"Info file not found at '{info_path}'")

    with open(info_path, encoding="utf-8") as f:
        info_data = yaml.safe_load(f)

    if not isinstance(info_data, dict):
        raise ValueError(f"Info file at '{info_path}' is not a valid YAML mapping")

    papis_id = info_data.get(ID_KEY_NAME)
    if papis_id is None:
        raise ValueError(f"Info file at '{info_path}' has no '{ID_KEY_NAME}' key")

    return str(papis_id)


# ---------------------------------------------------------------------------
# API client functions
# ---------------------------------------------------------------------------

#: Metadata fields that cannot be set through :func:`modify_document`
IMMUTABLE_METADATA_FIELDS = frozenset({"files", "notes", "papis_id"})

#: Sentinel to indicate JSON ``null`` (keyword argument not provided) in
#: :func:`modify_document`. See :data:`papis.client.UNSET`.
UNSET = client.UNSET

# Libraries
list_libraries = client.default_client.list_libraries
get_library_info = client.default_client.get_library_info
list_subfolders = client.default_client.list_subfolders

# Documents
get_documents = client.default_client.get_documents
get_document = client.default_client.get_document
create_document = client.default_client.create_document
modify_document = client.default_client.modify_document
delete_document = client.default_client.delete_document

# Files
list_files = client.default_client.list_files
add_file = client.default_client.add_file
get_file = client.default_client.get_file
replace_file = client.default_client.replace_file
delete_file = client.default_client.delete_file
rename_file = client.default_client.rename_file

# Notes
get_notes = client.default_client.get_notes
create_notes = client.default_client.create_notes
replace_notes = client.default_client.replace_notes
delete_notes = client.default_client.delete_notes
rename_notes = client.default_client.rename_notes

# Citations
get_citations = client.default_client.get_citations
fetch_citations = client.default_client.fetch_citations
delete_citations = client.default_client.delete_citations
get_cited_by = client.default_client.get_cited_by
fetch_cited_by = client.default_client.fetch_cited_by
delete_cited_by = client.default_client.delete_cited_by

# Exporters
list_export_formats = client.default_client.list_export_formats
export_documents = client.default_client.export_documents

# Sources
list_sources = client.default_client.list_sources
lookup_document = client.default_client.lookup_document
search_sources = client.default_client.search_sources
parse_content = client.default_client.parse_content

# Doctor
list_doctor_checks = client.default_client.list_doctor_checks
run_doctor = client.default_client.run_doctor

# Config
get_config = client.default_client.get_config

# Cache
clear_cache = client.default_client.clear_cache

# Capabilities
get_capabilities = client.default_client.get_capabilities

# Health
get_health = client.default_client.get_health


# ---------------------------------------------------------------------------
# API client convenience functions
# ---------------------------------------------------------------------------


def edit_notes(
    library: str,
    doc_id: str,
    *,
    git: bool | None = None,
) -> None:
    """Edit the notes of a document in the configured editor.

    Downloads the notes file content (or creates one from the server-side
    template if absent), writes it to a temporary file, opens it in the configured
    ``editor``, and uploads the result back to the server when the editor
    closes.

    :param library: library name.
    :param doc_id: document ``papis_id``.
    :param git: whether to commit changes to git (defaults to the server's ``use-git``
        option).
    """
    import os
    import tempfile

    from papis.utils import general_open

    content = get_notes(library, doc_id)
    if content is None:
        result = create_notes(library, doc_id, git=git)
        notes_name = result.name
        content = get_notes(library, doc_id) or b""
    else:
        doc = get_document(library, doc_id).metadata
        notes_name = doc.get("notes") or "notes.md"

    with tempfile.TemporaryDirectory() as tmpdir:
        notes_path = os.path.join(tmpdir, notes_name)
        with open(notes_path, "wb") as f:
            f.write(content)

        general_open(notes_path, "editor", wait=True)

        with open(notes_path, "rb") as f:
            new_content = f.read()

        if new_content != content:
            replace_notes(library, doc_id, notes_path, git=git)


def get_config_value(
    library: str,
    key: str,
    *,
    section: str = "settings",
) -> Any | None:
    """Fetch a single configuration value from the server.

    :param library: library name.
    :param key: configuration key to look up.
    :param section: configuration section (defaults to ``"settings"``).
    :returns: the configuration value, or *None* if the key is not found.
    """
    config = get_config(library)
    return config.sections.get(section, {}).get(key)


def find_duplicate(
    library: str,
    data: dict[str, Any],
    *,
    unique_keys: list[str] | None = None,
) -> DocumentResponse | None:
    """Find a matching document already in *library*.

    Iterates over *unique_keys* and queries the API for each key present in *data*.
    Returns the first match, or *None* if nothing matches.

    :param library: library name.
    :param data: document metadata to match against.
    :param unique_keys: keys to use for matching (defaults to the server's
        :confval:`unique-document-keys`).
    :returns: a :class:`~papis.server.models.DocumentResponse` or *None*.
    """
    if unique_keys is None:
        value = get_config_value(library, "unique-document-keys")
        unique_keys = [str(key) for key in value] if isinstance(value, list) else []

    for key in unique_keys:
        val = data.get(key)
        if val:
            try:
                # Use field:value syntax to match the specific key via the
                # docmatcher rather than a free-text search across all fields.
                query = f'{key}:"{val!s}"'
                response = get_documents(library, query=query)
                if response.documents:
                    return response.documents[0]
            except Exception as exc:
                logger.warning(
                    "Could not use field '%s' to check for duplicates: %s", key, exc
                )
                continue

    return None


def documents_to_query(
    docs: Sequence[DocumentLike],
) -> str:
    """Convert a list of documents into a query string for the API.

    Builds a ``papis_id:X OR papis_id:Y OR ...`` query, skipping documents without an
    id.

    :param docs: a list of documents.
    :raises ValueError: if no document has an id.
    :returns: a query string.
    """
    from papis.id import ID_KEY_NAME

    ids = [i for i in (d.get(ID_KEY_NAME) for d in docs) if i]
    if not ids:
        raise ValueError("Cannot query documents without a 'papis_id'")

    return " OR ".join(f"papis_id:{i}" for i in ids)


def has_filesystem_access() -> bool:
    """Check whether the server's filesystem is accessible to the client."""
    capabilities = client.default_client.get_capabilities()
    return capabilities.capabilities.filesystem_access


# ---------------------------------------------------------------------------
# Deprecated API functions
# ---------------------------------------------------------------------------


def save_doc(doc: Document) -> None:
    """Save the document to disk.

    .. deprecated::
        Use :func:`modify_document` instead.

    :param doc: an existing document.
    """
    # TODO: Add a DeprecationWarning once the core CLI no longer calls this.
    from papis.database import get_database

    db = get_database()
    doc.save()
    db.update(doc)


def get_all_documents_in_lib(library: str | None = None) -> list[Document]:
    """Get *all* documents in the given library.

    .. deprecated::
        Use :func:`get_documents` instead.

    :param library: a library name.
    :returns: a :class:`list` of all known documents in the library.
    """
    # TODO: Add a DeprecationWarning once the core CLI no longer calls this.
    from papis.database import get_database

    return get_database(library).get_all_documents()


def get_documents_in_dir(directory: str, search: str = "") -> list[Document]:
    """Get documents contained in the given *directory*.

    .. deprecated::
        Use :func:`get_documents` with the ``folder`` argument instead.

    :param directory: a path to a folder containing documents.
    :param search: a search string used to filter the documents.
    :returns: a :class:`list` of filtered documents from *directory*.
    """
    warnings.warn(
        "papis.api.get_documents_in_dir() is deprecated. "
        "Use papis.api.get_documents() instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    set_lib_from_name(directory)
    return get_documents_in_lib(directory, search)


def get_documents_in_lib(
    library: str | None = None,
    search: dict[str, Any] | str = "",
) -> list[Document]:
    """Get documents contained in the given *library*.

    .. deprecated::
        Use :func:`get_documents` instead.

    :param library: a library name.
    :param search: a search parameter used to filter the documents.
    :returns: a :class:`list` of filtered documents from *library*.
    """
    # TODO: Add a DeprecationWarning once the core CLI no longer calls this.
    from papis.database import get_database

    db = get_database(library)

    if isinstance(search, str):
        return db.query(search)
    elif isinstance(search, dict):
        return db.query_dict(search)
    else:
        raise TypeError(f"Unknown search parameter: '{search}'")


def clear_lib_cache(lib: str | None = None) -> None:
    """Clear the cache associated with a library.

    .. deprecated::
        Use :func:`clear_cache` instead.

    If no library is given, then the current library is used.

    :param lib: a library name.
    """
    warnings.warn(
        "papis.api.clear_lib_cache() is deprecated. "
        "Use papis.api.clear_cache() instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    from papis.database import get_database

    get_database(lib).clear()


def doi_to_data(doi: str) -> dict[str, Any]:
    """Get metadata for the given *doi* by querying Crossref.

    :param doi: a valid DOI (Document Object Identifier).
    :returns: metadata for the given identifier.
    """
    warnings.warn(
        "papis.api.doi_to_data() is deprecated. "
        "Use papis.api.lookup_document() instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    from papis.crossref import doi_to_data as _doi_to_data

    return _doi_to_data(doi)


def get_libraries() -> list[str]:
    """List all library names from the configuration files.

    .. deprecated::
        Use :func:`list_libraries` instead.

    :returns: a :class:`list` of library names.
    """
    # TODO: Add a DeprecationWarning once the core CLI no longer calls this.
    return papis.config.get_libs()


def edit_file(file_path: str, wait: bool = True) -> None:
    """
    Edit the given file using the configured ``editor``.

    .. deprecated::
        Use :func:`edit_document` for document metadata or
        :func:`edit_notes` for document notes instead.

    :param file_path: a path to a file.
    :param wait: if *True*, wait for the completion of the editor before
        continuing execution (blocking behavior).
    """
    # TODO: Add a DeprecationWarning once the core CLI no longer calls this.
    from papis.utils import general_open

    general_open(file_path, "editor", wait=wait)


def pick_subfolder(
    library: str,
) -> str | None:
    """Pick a subfolder from *library* using the configured picker.

    .. deprecated::
        Use :func:`papis.pick.pick_subfolder_from_lib` instead.

    :param library: library name.
    :returns: the selected subfolder relative to the library root,
        or *None* if there are no subfolders or the user cancels.
    """
    warnings.warn(
        "papis.api.pick_subfolder() is deprecated. "
        "Use papis.pick.pick_subfolder_from_lib() instead.",
        DeprecationWarning,
        stacklevel=2,
    )

    subfolders = list_subfolders(library).subfolders
    if not subfolders:
        return None

    from papis.tui.utils import select_range

    indices = select_range(
        subfolders,
        "Select a subfolder (for instance 0, 1, 3-10, a, all...)",
    )
    if not indices:
        return None

    selected = subfolders[indices[0]]
    return None if selected == "." else selected
