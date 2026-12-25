"""Notes endpoints.

Manage notes attached to documents. All operations also update the document's
``info.yaml``.
"""

from __future__ import annotations

import pathlib
import shutil
from typing import TYPE_CHECKING, Annotated

from fastapi import Body, File, Form, Header, Path, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse

import papis.config
import papis.document
import papis.format
from papis.notes import notes_path_ensured
from papis.paths import make_unique_file, normalize_path_part
from papis.server import exceptions, git as server_git
from papis.server.models import (
    NotesName,
)
from papis.server.routes.documents import (
    ensure_flat_name,
    get_doc,
    get_folder,
    make_format_pattern,
)
from papis.server.routes.files import overwrite_file
from papis.server.routes.libraries import get_db, library_router
from papis.server.security import ensure_within_root

if TYPE_CHECKING:
    from papis.document import Document
    from papis.strings import AnyString


def _check_notes_in_metadata(id: str, doc: Document) -> None:
    """Check if *doc* has notes.

    :raises ResourceNotFoundError: If the document has no notes.
    """
    if not doc.get("notes"):
        raise exceptions.ResourceNotFoundError(
            f"Document '{id}' has no notes",
            type=exceptions.ErrorCode.NOTES_NOT_FOUND,
            context={"id": id},
        )


def _get_notes_path(id: str, doc: Document, doc_folder: pathlib.Path) -> pathlib.Path:
    """Return the notes file path.

    :raises ResourceNotFoundError: If the document has no notes or the notes file
        does not exist on disk.
    """
    _check_notes_in_metadata(id, doc)

    notes_name = str(doc["notes"])
    filepath = doc_folder / notes_name
    if not filepath.exists():
        raise exceptions.ResourceNotFoundError(
            f"Notes file '{notes_name}' in document '{id}' not found on disk",
            type=exceptions.ErrorCode.NOTES_NOT_FOUND,
            context={"id": id, "notes": notes_name},
        )

    return filepath


def _make_notes_name(
    doc: Document,
    filename: AnyString | None = None,
) -> str:
    """Return the normalized notes name.

    :raises BadRequestError: If the pattern yields no usable file name.
    """
    if filename is None:
        filename = papis.config.getformatpattern("notes-name")

    name = normalize_path_part(papis.format.format(filename, doc, default=""))
    if not name:
        raise exceptions.BadRequestError(
            f"Notes name pattern '{filename}' produced no usable file name",
            type=exceptions.ErrorCode.MISSING_FIELD,
            context={"fields": ["filename"]},
        )

    return ensure_flat_name(name, kind="notes")


@library_router.get(
    "/documents/{id}/notes",
    tags=["Document Notes"],
    response_model=None,
    responses=exceptions.ResourceNotFoundError.responses(
        types=[
            exceptions.ErrorCode.LIBRARY_NOT_FOUND,
            exceptions.ErrorCode.DOCUMENT_NOT_FOUND,
            exceptions.ErrorCode.NOTES_NOT_FOUND,
        ]
    ),
)
async def get_notes(
    library: Annotated[str, Path(description="Library name")],
    id: Annotated[str, Path(description="Document ID")],
    if_none_match: Annotated[str | None, Header(alias="If-None-Match")] = None,
) -> FileResponse | Response:
    """Download a document's notes file.

    Supports conditional requests via the ``If-None-Match`` header. Standard responses
    include an ``ETag`` based on the notes file's modification time. If the client
    sends a request with a ``If-None-Match`` matching the notes file's modification
    time, a ``304 Not Modified`` response is returned instead of the notes file.
    """
    db = get_db(library)
    doc = get_doc(db, id)
    doc_folder = get_folder(doc)

    file_path = _get_notes_path(id, doc, doc_folder)

    mtime = f'"{file_path.stat().st_mtime:.6f}"'
    if if_none_match == mtime:
        return Response(status_code=304)

    return FileResponse(file_path, filename=file_path.name, headers={"ETag": mtime})


@library_router.post(
    "/documents/{id}/notes",
    status_code=201,
    tags=["Document Notes"],
    responses={
        **exceptions.ResourceNotFoundError.responses(
            types=[
                exceptions.ErrorCode.LIBRARY_NOT_FOUND,
                exceptions.ErrorCode.DOCUMENT_NOT_FOUND,
            ]
        ),
        **exceptions.BadRequestError.responses(
            types=[
                exceptions.ErrorCode.PATH_ESCAPE,
                exceptions.ErrorCode.INVALID_NAME,
                exceptions.ErrorCode.MISSING_FIELD,
            ]
        ),
        **exceptions.ConflictError.responses(types=[exceptions.ErrorCode.NOTES_EXIST]),
        **exceptions.PreconditionFailedError.responses(
            types=[exceptions.ErrorCode.NOT_A_GIT_REPOSITORY]
        ),
    },
)
async def create_notes(
    request: Request,
    library: Annotated[str, Path(description="Library name")],
    id: Annotated[str, Path(description="Document ID")],
    file_upload: Annotated[
        UploadFile | None, File(description="Notes file content")
    ] = None,
    filename: Annotated[
        str | None,
        Form(
            description="Notes filename format pattern"
            " (uses the ``notes-name`` option if omitted)"
        ),
    ] = None,
    filename_formatter: Annotated[
        str | None,
        Form(
            description="Formatter for ``filename``"
            " (required when ``filename`` is given)"
        ),
    ] = None,
    git: Annotated[
        bool | None,
        Query(
            description="Commit changes to git (uses the ``use-git`` option if omitted)"
        ),
    ] = None,
) -> NotesName:
    """Add a notes file to a document.

    An explicit *filename* is normalized and made unique if needed. The name of the file
    in the *file_upload* is ignored.
    """

    db = get_db(library)
    doc = get_doc(db, id)
    doc_folder = get_folder(doc)
    do_git = server_git.should_use_git(git, doc_folder, root=request.state.lib_path)

    if doc.get("notes"):
        raise exceptions.ConflictError(
            f"Document '{id}' already has notes",
            type=exceptions.ErrorCode.NOTES_EXIST,
            context={"id": id},
        )

    # Early check. Reject path traversal in the raw filename parameter
    # before it reaches core Papis functions.
    if filename is not None:
        ensure_within_root(doc_folder / filename, doc_folder)

    file_name = _make_notes_name(
        doc,
        make_format_pattern(filename, filename_formatter, pattern_field="filename"),
    )

    # Late check. Format patterns could potentially insert arbitrary strings
    file_path = ensure_within_root(doc_folder / file_name, doc_folder)
    file_path = pathlib.Path(make_unique_file(file_path))
    doc["notes"] = file_path.name
    if file_upload is not None and file_upload.size != 0:
        with open(file_path, "xb") as dest:
            shutil.copyfileobj(file_upload.file, dest)
    else:
        notes_path_ensured(doc)

    doc.save()
    db.update(doc)

    if do_git:
        server_git.add_and_commit(
            doc_folder,
            doc["notes"],
            f"Add notes to '{papis.document.describe(doc)}'",
        )
    return NotesName(name=str(doc["notes"]))


@library_router.put(
    "/documents/{id}/notes",
    tags=["Document Notes"],
    responses=exceptions.ResourceNotFoundError.responses(
        types=[
            exceptions.ErrorCode.LIBRARY_NOT_FOUND,
            exceptions.ErrorCode.DOCUMENT_NOT_FOUND,
            exceptions.ErrorCode.NOTES_NOT_FOUND,
        ]
    )
    | exceptions.PreconditionFailedError.responses(
        types=[exceptions.ErrorCode.NOT_A_GIT_REPOSITORY]
    ),
)
async def replace_notes(
    request: Request,
    library: Annotated[str, Path(description="Library name")],
    id: Annotated[str, Path(description="Document ID")],
    file_upload: UploadFile = File(description="Notes file content"),  # ruff:ignore[function-call-in-parameter-default]
    git: Annotated[
        bool | None,
        Query(
            description="Commit changes to git (uses the ``use-git`` option if omitted)"
        ),
    ] = None,
) -> NotesName:
    """Replace the content of a document's notes file."""

    db = get_db(library)
    doc = get_doc(db, id)
    doc_folder = get_folder(doc)
    file_path = _get_notes_path(id, doc, doc_folder)
    do_git = server_git.should_use_git(git, doc_folder, root=request.state.lib_path)

    overwrite_file(file_upload, file_path)

    if do_git:
        server_git.add_and_commit(
            doc_folder,
            file_path.name,
            f"Update notes for '{papis.document.describe(doc)}'",
        )

    return NotesName(name=file_path.name)


@library_router.delete(
    "/documents/{id}/notes",
    status_code=204,
    tags=["Document Notes"],
    responses=exceptions.ResourceNotFoundError.responses(
        types=[
            exceptions.ErrorCode.LIBRARY_NOT_FOUND,
            exceptions.ErrorCode.DOCUMENT_NOT_FOUND,
            exceptions.ErrorCode.NOTES_NOT_FOUND,
        ]
    )
    | exceptions.PreconditionFailedError.responses(
        types=[exceptions.ErrorCode.NOT_A_GIT_REPOSITORY]
    ),
)
async def delete_notes(
    request: Request,
    library: Annotated[str, Path(description="Library name")],
    id: Annotated[str, Path(description="Document ID")],
    git: Annotated[
        bool | None,
        Query(
            description="Commit changes to git (uses the ``use-git`` option if omitted)"
        ),
    ] = None,
) -> None:
    """Delete a document's notes file."""
    db = get_db(library)
    doc = get_doc(db, id)
    doc_folder = get_folder(doc)
    do_git = server_git.should_use_git(git, doc_folder, root=request.state.lib_path)

    _check_notes_in_metadata(id, doc)
    notes_name = str(doc["notes"])

    (doc_folder / notes_name).unlink(missing_ok=True)

    del doc["notes"]
    doc.save()
    db.update(doc)

    if do_git:
        server_git.rm_cached(doc_folder, notes_name)
        server_git.add_and_commit(
            doc_folder,
            papis.config.getstring("info-name"),
            f"Remove notes for '{papis.document.describe(doc)}'",
        )


@library_router.patch(
    "/documents/{id}/notes",
    tags=["Document Notes"],
    responses={
        **exceptions.ResourceNotFoundError.responses(
            types=[
                exceptions.ErrorCode.LIBRARY_NOT_FOUND,
                exceptions.ErrorCode.DOCUMENT_NOT_FOUND,
                exceptions.ErrorCode.NOTES_NOT_FOUND,
            ]
        ),
        **exceptions.BadRequestError.responses(
            types=[
                exceptions.ErrorCode.PATH_ESCAPE,
                exceptions.ErrorCode.INVALID_NAME,
                exceptions.ErrorCode.MISSING_FIELD,
            ]
        ),
        **exceptions.ConflictError.responses(types=[exceptions.ErrorCode.FILE_EXISTS]),
        **exceptions.PreconditionFailedError.responses(
            types=[exceptions.ErrorCode.NOT_A_GIT_REPOSITORY]
        ),
    },
)
async def rename_notes(
    request: Request,
    library: Annotated[str, Path(description="Library name")],
    id: Annotated[str, Path(description="Document ID")],
    filename: Annotated[
        str | None,
        Body(
            description="New name or format pattern"
            " (uses the ``notes-name`` option if omitted)",
            embed=True,
        ),
    ] = None,
    filename_formatter: Annotated[
        str | None,
        Body(
            description="Formatter for ``filename``"
            " (required when ``filename`` is given)",
            embed=True,
        ),
    ] = None,
    git: Annotated[
        bool | None,
        Query(
            description="Commit changes to git (uses the ``use-git`` option if omitted)"
        ),
    ] = None,
) -> NotesName:
    """Rename a document's notes file.

    An explicit *filename* is normalized and must be free (``409 Conflict``
    otherwise). Without *filename*, the server generates a unique notes filename.
    """
    db = get_db(library)
    doc = get_doc(db, id)
    doc_folder = get_folder(doc)
    do_git = server_git.should_use_git(git, doc_folder, root=request.state.lib_path)

    file_path_old = _get_notes_path(id, doc, doc_folder)

    # Early check. Reject path traversal in the raw filename parameter
    # before it reaches core Papis functions.
    if filename is not None:
        ensure_within_root(doc_folder / filename, doc_folder)

    file_name_new = _make_notes_name(
        doc,
        make_format_pattern(filename, filename_formatter, pattern_field="filename"),
    )
    if file_name_new == file_path_old.name:
        return NotesName(name=file_name_new)

    file_path_new = doc_folder / file_name_new
    # Late check. Format patterns could potentially insert arbitrary strings
    file_path_new = ensure_within_root(file_path_new, doc_folder)
    if filename is None:
        file_path_new = pathlib.Path(make_unique_file(file_path_new))
    elif file_path_new.exists():
        raise exceptions.ConflictError(
            f"Notes file '{file_name_new}' already exists in document '{id}'",
            type=exceptions.ErrorCode.FILE_EXISTS,
            context={"id": id, "file": file_name_new},
        )

    file_path_old.rename(file_path_new)

    doc["notes"] = file_path_new.name
    doc.save()
    db.update(doc)

    if do_git:
        server_git.rm_cached(doc_folder, file_path_old.name)
        server_git.add_and_commit(
            doc_folder,
            [file_path_new.name, papis.config.getstring("info-name")],
            f"Rename notes for '{papis.document.describe(doc)}'",
        )

    return NotesName(name=file_path_new.name)
