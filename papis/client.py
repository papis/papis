"""HTTP client for the Papis API server."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, overload
from urllib.parse import quote

import httpx2

import papis.config
import papis.logging
from papis.server import PREFIX
from papis.server.models import (
    CapabilitiesResponse,
    CitationsResponse,
    CitedByResponse,
    ConfigResponse,
    DoctorChecksResponse,
    DoctorResponse,
    DocumentResponse,
    DocumentsResponse,
    ExportFormatsResponse,
    FileName,
    FilesResponse,
    HealthResponse,
    LibrariesResponse,
    LibraryResponse,
    NotesName,
    ProblemResponse,
    SourceLookupRequest,
    SourceLookupResponse,
    SourceParseRequest,
    SourceParseResponse,
    SourceSearchRequest,
    SourceSearchResponse,
    SourcesResponse,
    SubfoldersResponse,
)
from papis.strings import AnyString, FormatPattern

logger = papis.logging.get_logger(__name__)


# Client models extend the server's with the ``version`` from the ``ETag`` header.
class DocumentResponseClient(DocumentResponse):
    """A document with its folder path and the version of the response."""

    version: int = 0


class DocumentsResponseClient(DocumentsResponse):
    """A page of documents with the version of the response."""

    version: int = 0


class PapisClientError(Exception):
    """Error raised when an API request fails."""


class PapisApiError(PapisClientError):
    """Error reported by the server.

    The server packages every error it raises as a RFC 7807 problem detail. However,
    it may emit other errors (proxy 502 pages, framework 404/405 responses, crash
    output) that do not conform to this.

    :param detail: human-readable explanation, or the verbatim body if the response was
        not a problem detail.
    :param status_code: status code of the response.
    :param type: machine-readable identifier, or *None* if the response was not a
        problem detail.
    :param context: optional key/value pairs identifying the resources involved.
    """

    def __init__(
        self,
        detail: str,
        *,
        status_code: int,
        type: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.type = type
        self.context = context or {}
        self.status_code = status_code


class _UnsetType:
    """Type of the :data:`UNSET` sentinel."""

    def __repr__(self) -> str:
        return "UNSET"


#: Sentinel for a keyword argument that was not provided.
#:
#: This is needed because JSON (and the API server) distinguish between explicit
#: ``null`` #: and absent values. This value is used to tell the server to leave a field
#: unchanged.
UNSET = _UnsetType()


def _split_format_pattern(
    pattern: AnyString | None,
) -> tuple[str | None, str | None]:
    """Split a format pattern into its wire pattern and formatter fields."""
    formatter: str | None = None
    if isinstance(pattern, FormatPattern):
        formatter = pattern.formatter
        pattern = pattern.pattern

    if not pattern:
        return None, None
    return pattern, formatter or papis.config.getstring("formatter")


def _check_response(response: httpx2.Response) -> httpx2.Response:
    """Inspect a response and raise :class:`PapisClientError` for errors.

    The server labels every error it raises with a ``type`` (RFC 7807), so a body with a
    ``type`` that does not validate is a server bug. Bodies without a ``type`` are
    reported verbatim.

    :param response: An HTTP response.
    :returns: The unchanged *response* on success.
    :raises PapisApiError: If the server returned a 4xx/5xx error.
    :raises pydantic.ValidationError: If the ``type`` does not match the server's model.
    """

    if response.is_success or response.status_code == 304:
        return response

    try:
        body = response.json()
    except ValueError:
        body = None

    if isinstance(body, dict) and "type" in body:
        problem = ProblemResponse.model_validate(body)
        raise PapisApiError(
            detail=problem.detail,
            type=problem.type,
            context=problem.context,
            status_code=response.status_code,
        )

    raise PapisApiError(
        detail=response.text or f"HTTP {response.status_code}",
        status_code=response.status_code,
    )


def _add_write_flags(
    git: bool | None = None,
    auto_doctor: bool | None = None,
) -> dict[str, str]:
    """Build query params for optional git and auto-doctor flags."""
    params: dict[str, str] = {}
    if git is not None:
        params["git"] = "true" if git else "false"
    if auto_doctor is not None:
        params["auto_doctor"] = "true" if auto_doctor else "false"
    return params


def _etag_version(response: httpx2.Response) -> int:
    """Parse the integer version from a response's ``ETag`` header.

    :param response: An HTTP response.
    :returns: The version.
    :raises ValueError: If the header is missing or not an integer (server bug).
    """
    return int(response.headers.get("etag", "").strip('"'))


def _if_none_match(version: int | None) -> dict[str, str]:
    """Build ``If-None-Match`` headers for a version, or nothing if *None*."""
    return {"If-None-Match": f'"{version}"'} if version is not None else {}


def _if_match(version: int | None) -> dict[str, str]:
    """Build ``If-Match`` headers for a version, or nothing if *None*."""
    return {"If-Match": f'"{version}"'} if version is not None else {}


class Client(httpx2.Client):
    """HTTP client for the Papis API server."""

    def __init__(
        self,
        *,
        overrides: dict[str, dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._overrides = overrides

    def _request(self, method: str, *segments: str, **kwargs: Any) -> httpx2.Response:
        """Make an HTTP request to ``/api/v1/<segments>``."""
        server_url = papis.config.getstring("server-url")
        path = "/".join([PREFIX, *(quote(s, safe="") for s in segments)])
        url = f"{server_url.rstrip('/')}{path}"

        headers = dict(kwargs.pop("headers", None) or {})
        if self._overrides:
            headers["X-Papis-Config-Override"] = json.dumps(self._overrides)

        try:
            return _check_response(
                super().request(
                    method,
                    url,
                    headers=headers,
                    timeout=papis.config.getfloat("server-request-timeout"),
                    **kwargs,
                )
            )
        except httpx2.RequestError as exc:
            raise PapisClientError(
                f"Request to the server failed: {exc}",
            ) from exc

    def set_overrides(self, overrides: dict[str, dict[str, Any]]) -> None:
        """Set per-request config overrides."""
        self._overrides = overrides

    # --- Libraries -------------------------------------------------------------

    def list_libraries(self) -> LibrariesResponse:
        """Get information about all libraries."""
        response = self._request("GET", "libraries")
        return LibrariesResponse.model_validate_json(response.content)

    def get_library_info(self, name: str) -> LibraryResponse:
        """Get information about a library by name."""
        response = self._request("GET", "libraries", name)
        return LibraryResponse.model_validate_json(response.content)

    def list_subfolders(self, library: str) -> SubfoldersResponse:
        """List organizational subfolders within a library."""

        response = self._request("GET", "libraries", library, "subfolders")
        return SubfoldersResponse.model_validate_json(response.content)

    # --- Documents -------------------------------------------------------------

    @overload
    def get_documents(
        self,
        library: str,
        query: str = "",
        *,
        folder: str | None = None,
        since_version: int | None = None,
        id: list[str] | None = None,
        sort: str | None = None,
        reverse: bool | None = None,
        limit: int | None = None,
        offset: int = 0,
        version: None = None,
    ) -> DocumentsResponseClient: ...

    @overload
    def get_documents(
        self,
        library: str,
        query: str = "",
        *,
        folder: str | None = None,
        since_version: int | None = None,
        id: list[str] | None = None,
        sort: str | None = None,
        reverse: bool | None = None,
        limit: int | None = None,
        offset: int = 0,
        version: int,
    ) -> DocumentsResponseClient | None: ...

    def get_documents(
        self,
        library: str,
        query: str = "",
        *,
        folder: str | None = None,
        since_version: int | None = None,
        id: list[str] | None = None,
        sort: str | None = None,
        reverse: bool | None = None,
        limit: int | None = None,
        offset: int = 0,
        version: int | None = None,
    ) -> DocumentsResponseClient | None:
        """Get documents."""
        params: dict[str, Any] = {}
        if query:
            params["q"] = query
        if folder is not None:
            params["folder"] = folder
        if since_version is not None:
            params["since_version"] = since_version
        if id:
            params["id"] = id
        if sort is not None:
            params["sort"] = sort
        if reverse is not None:
            params["reverse"] = str(reverse).lower()
        if limit is not None:
            params["limit"] = limit
        if offset:
            params["offset"] = offset

        response = self._request(
            "GET",
            "libraries",
            library,
            "documents",
            params=params,
            headers=_if_none_match(version),
        )
        if response.status_code == 304:
            return None

        page = DocumentsResponseClient.model_validate_json(response.content)
        page.version = _etag_version(response)
        return page

    @overload
    def get_document(
        self,
        library: str,
        id: str,
        *,
        version: None = None,
    ) -> DocumentResponseClient: ...

    @overload
    def get_document(
        self,
        library: str,
        id: str,
        *,
        version: int,
    ) -> DocumentResponseClient | None: ...

    def get_document(
        self,
        library: str,
        id: str,
        *,
        version: int | None = None,
    ) -> DocumentResponseClient | None:
        """Get a single document and its folder."""
        response = self._request(
            "GET",
            "libraries",
            library,
            "documents",
            id,
            headers=_if_none_match(version),
        )
        if response.status_code == 304:
            return None

        document = DocumentResponseClient.model_validate_json(response.content)
        document.version = _etag_version(response)
        return document

    def create_document(
        self,
        library: str,
        data: dict[str, Any],
        *,
        files: list[str] | None = None,
        link_files: list[str] | None = None,
        folder: AnyString | None = None,
        filename: AnyString | None = None,
        auto_doctor: bool | None = None,
        git: bool | None = None,
    ) -> DocumentResponseClient:
        """Create a new document."""
        params = _add_write_flags(auto_doctor=auto_doctor, git=git)

        form_data: dict[str, Any] = {"metadata": json.dumps(data)}
        folder_pattern, folder_formatter = _split_format_pattern(folder)
        if folder_pattern is not None:
            form_data["folder"] = folder_pattern
            form_data["folder_formatter"] = folder_formatter

        filename_pattern, filename_formatter = _split_format_pattern(filename)
        if filename_pattern is not None:
            form_data["filename"] = filename_pattern
            form_data["filename_formatter"] = filename_formatter
        if link_files:
            for p in link_files:
                form_data.setdefault("link_files", []).append(p)

        file_uploads: list[tuple[str, tuple[str, bytes, str]]] = []
        if files:
            for fp in files:
                name = Path(fp).name
                with open(fp, "rb") as f:
                    content = f.read()
                file_uploads.append((
                    "files",
                    (name, content, "application/octet-stream"),
                ))

        response = self._request(
            "POST",
            "libraries",
            library,
            "documents",
            params=params,
            data=form_data,
            files=file_uploads,
        )

        document = DocumentResponseClient.model_validate_json(response.content)
        document.version = _etag_version(response)
        return document

    def modify_document(
        self,
        library: str,
        id: str,
        *,
        data: dict[str, Any] | None = None,
        folder: AnyString | _UnsetType | None = UNSET,
        auto_doctor: bool | None = None,
        git: bool | None = None,
        version: int | None = None,
    ) -> DocumentResponseClient:
        """Update a document's metadata, move it, or both."""
        params = _add_write_flags(auto_doctor=auto_doctor, git=git)

        body: dict[str, Any] = {}
        if data is not None:
            body["metadata"] = data
        if not isinstance(folder, _UnsetType):
            folder_pattern, folder_formatter = _split_format_pattern(folder)
            body["folder"] = folder_pattern
            if folder_pattern is not None:
                body["folder_formatter"] = folder_formatter

        response = self._request(
            "PATCH",
            "libraries",
            library,
            "documents",
            id,
            params=params,
            json=body,
            headers=_if_match(version),
        )

        document = DocumentResponseClient.model_validate_json(response.content)
        document.version = _etag_version(response)
        return document

    def delete_document(
        self,
        library: str,
        id: str,
        *,
        git: bool | None = None,
        version: int | None = None,
    ) -> None:
        """Delete a document."""
        params = _add_write_flags(git=git)

        self._request(
            "DELETE",
            "libraries",
            library,
            "documents",
            id,
            params=params,
            headers=_if_match(version),
        )

    # --- Files -----------------------------------------------------------------

    def list_files(self, library: str, id: str) -> FilesResponse:
        """List files attached to a document."""

        response = self._request("GET", "libraries", library, "documents", id, "files")
        return FilesResponse.model_validate_json(response.content)

    def add_file(
        self,
        library: str,
        id: str,
        *,
        file_path: str | None = None,
        link_file: str | None = None,
        filename: AnyString | None = None,
        git: bool | None = None,
    ) -> FileName:
        """Add a file to a document."""

        params = _add_write_flags(git=git)

        form_data: dict[str, Any] = {}
        filename_pattern, filename_formatter = _split_format_pattern(filename)
        if filename_pattern:
            form_data["filename"] = filename_pattern
            form_data["filename_formatter"] = filename_formatter
        if link_file:
            form_data["link_file"] = link_file

        file_uploads: list[tuple[str, tuple[str, bytes, str]]] = []
        if file_path is not None:
            with open(file_path, "rb") as f:
                content = f.read()
            name = filename_pattern or Path(file_path).name
            file_uploads.append((
                "file_upload",
                (name, content, "application/octet-stream"),
            ))

        response = self._request(
            "POST",
            "libraries",
            library,
            "documents",
            id,
            "files",
            params=params,
            data=form_data,
            files=file_uploads,
        )
        return FileName.model_validate_json(response.content)

    def get_file(self, library: str, id: str, file_name: str) -> bytes:
        """Download a file attached to a document."""
        response = self._request(
            "GET",
            "libraries",
            library,
            "documents",
            id,
            "files",
            file_name,
        )
        return response.content

    def replace_file(
        self,
        library: str,
        id: str,
        file_name: str,
        file_path: str,
        git: bool | None = None,
    ) -> FileName:
        """Replace a file attached to a document."""

        params = _add_write_flags(git=git)

        with open(file_path, "rb") as f:
            content = f.read()

        response = self._request(
            "PUT",
            "libraries",
            library,
            "documents",
            id,
            "files",
            file_name,
            params=params,
            files={"file_upload": (file_name, content, "application/octet-stream")},
        )
        return FileName.model_validate_json(response.content)

    def delete_file(
        self,
        library: str,
        id: str,
        file_name: str,
        git: bool | None = None,
    ) -> None:
        """Delete a file from a document."""
        params = _add_write_flags(git=git)

        self._request(
            "DELETE",
            "libraries",
            library,
            "documents",
            id,
            "files",
            file_name,
            params=params,
        )

    def rename_file(
        self,
        library: str,
        id: str,
        file_name: str,
        new_filename: AnyString | None = None,
        git: bool | None = None,
    ) -> FileName:
        """Rename a file attached to a document."""

        params = _add_write_flags(git=git)
        filename_pattern, filename_formatter = _split_format_pattern(new_filename)
        body: dict[str, Any] = {"filename": filename_pattern}
        if filename_pattern is not None:
            body["filename_formatter"] = filename_formatter

        response = self._request(
            "PATCH",
            "libraries",
            library,
            "documents",
            id,
            "files",
            file_name,
            params=params,
            json=body,
        )
        return FileName.model_validate_json(response.content)

    # --- Notes -----------------------------------------------------------------

    def get_notes(self, library: str, id: str) -> bytes | None:
        """Get the notes file attached to a document."""
        try:
            response = self._request(
                "GET",
                "libraries",
                library,
                "documents",
                id,
                "notes",
            )
        except PapisApiError as e:
            if e.type == "/errors/notes-not-found":
                return None
            raise
        return response.content

    def create_notes(
        self,
        library: str,
        id: str,
        *,
        filename: AnyString | None = None,
        content: bytes | None = None,
        git: bool | None = None,
    ) -> NotesName:
        """Create a notes file."""

        params = _add_write_flags(git=git)

        form_data: dict[str, Any] = {}
        filename_pattern, filename_formatter = _split_format_pattern(filename)
        if filename_pattern:
            form_data["filename"] = filename_pattern
            form_data["filename_formatter"] = filename_formatter

        file_uploads: list[tuple[str, tuple[str, bytes, str]]] = []
        if content is not None:
            # NOTE: The API server names the notes file from the ``filename`` form field
            # or the ``notes-name`` option. The filename here is a placeholder.
            file_uploads.append((
                "file_upload",
                ("notes", content, "text/plain"),
            ))

        response = self._request(
            "POST",
            "libraries",
            library,
            "documents",
            id,
            "notes",
            params=params,
            data=form_data,
            files=file_uploads,
        )
        return NotesName.model_validate_json(response.content)

    def replace_notes(
        self,
        library: str,
        id: str,
        file_path: str,
        git: bool | None = None,
    ) -> NotesName:
        """Replace the content of the notes file."""

        params = _add_write_flags(git=git)

        with open(file_path, "rb") as f:
            content = f.read()

        # NOTE: The server overwrites the existing notes file, ignoring the uploaded
        # name. The filename here is a placeholder.
        response = self._request(
            "PUT",
            "libraries",
            library,
            "documents",
            id,
            "notes",
            params=params,
            files={"file_upload": ("notes", content, "text/plain")},
        )
        return NotesName.model_validate_json(response.content)

    def delete_notes(
        self,
        library: str,
        id: str,
        git: bool | None = None,
    ) -> None:
        """Delete the notes file attached to a document."""
        params = _add_write_flags(git=git)

        self._request(
            "DELETE",
            "libraries",
            library,
            "documents",
            id,
            "notes",
            params=params,
        )

    def rename_notes(
        self,
        library: str,
        id: str,
        new_filename: AnyString | None = None,
        git: bool | None = None,
    ) -> NotesName:
        """Rename the notes file attached to a document."""

        params = _add_write_flags(git=git)
        filename_pattern, filename_formatter = _split_format_pattern(new_filename)
        body: dict[str, Any] = {"filename": filename_pattern}
        if filename_pattern is not None:
            body["filename_formatter"] = filename_formatter

        response = self._request(
            "PATCH",
            "libraries",
            library,
            "documents",
            id,
            "notes",
            params=params,
            json=body,
        )
        return NotesName.model_validate_json(response.content)

    # --- Citations -------------------------------------------------------------

    def get_citations(self, library: str, id: str) -> CitationsResponse:
        """Get citations for a document."""

        response = self._request(
            "GET",
            "libraries",
            library,
            "documents",
            id,
            "citations",
        )
        return CitationsResponse.model_validate_json(response.content)

    def fetch_citations(
        self,
        library: str,
        id: str,
        git: bool | None = None,
    ) -> CitationsResponse:
        """Fetch citations from Crossref and save them."""

        params = _add_write_flags(git=git)

        response = self._request(
            "POST",
            "libraries",
            library,
            "documents",
            id,
            "citations",
            params=params,
        )
        return CitationsResponse.model_validate_json(response.content)

    def delete_citations(
        self,
        library: str,
        id: str,
        git: bool | None = None,
    ) -> None:
        """Delete the citations file for a document."""
        params = _add_write_flags(git=git)

        self._request(
            "DELETE",
            "libraries",
            library,
            "documents",
            id,
            "citations",
            params=params,
        )

    def get_cited_by(self, library: str, id: str) -> CitedByResponse:
        """Get documents that cite a given document."""

        response = self._request(
            "GET",
            "libraries",
            library,
            "documents",
            id,
            "cited-by",
        )
        return CitedByResponse.model_validate_json(response.content)

    def fetch_cited_by(
        self,
        library: str,
        id: str,
        git: bool | None = None,
    ) -> CitedByResponse:
        """Fetch cited-by data from the library and save it."""

        params = _add_write_flags(git=git)

        response = self._request(
            "POST",
            "libraries",
            library,
            "documents",
            id,
            "cited-by",
            params=params,
        )
        return CitedByResponse.model_validate_json(response.content)

    def delete_cited_by(
        self,
        library: str,
        id: str,
        git: bool | None = None,
    ) -> None:
        """Delete the cited-by file for a document."""
        params = _add_write_flags(git=git)

        self._request(
            "DELETE",
            "libraries",
            library,
            "documents",
            id,
            "cited-by",
            params=params,
        )

    # --- Exporters -------------------------------------------------------------

    def list_export_formats(self, library: str) -> ExportFormatsResponse:
        """List all available export formats."""

        response = self._request("GET", "libraries", library, "export")
        return ExportFormatsResponse.model_validate_json(response.content)

    def export_documents(
        self,
        library: str,
        documents: list[dict[str, Any]],
        format: str,
    ) -> str:
        """Export arbitrary document data to a named format."""
        response = self._request(
            "POST",
            "libraries",
            library,
            "export",
            params={"format": format},
            json={"documents": documents},
        )
        return response.text

    # --- Sources ---------------------------------------------------------------

    def list_sources(self, library: str) -> SourcesResponse:
        """List all available sources and their capabilities."""

        response = self._request("GET", "libraries", library, "sources")
        return SourcesResponse.model_validate_json(response.content)

    def lookup_document(
        self,
        library: str,
        request: SourceLookupRequest,
    ) -> SourceLookupResponse:
        """Look up a document."""

        response = self._request(
            "POST",
            "libraries",
            library,
            "sources",
            "lookup",
            json=request.model_dump(),
        )
        return SourceLookupResponse.model_validate_json(response.content)

    def search_sources(
        self,
        library: str,
        request: SourceSearchRequest,
    ) -> SourceSearchResponse:
        """Search for documents."""

        response = self._request(
            "POST",
            "libraries",
            library,
            "sources",
            "search",
            json=request.model_dump(),
        )
        return SourceSearchResponse.model_validate_json(response.content)

    def parse_content(
        self,
        library: str,
        request: SourceParseRequest,
    ) -> SourceParseResponse:
        """Parse metadata formats into documents."""

        response = self._request(
            "POST",
            "libraries",
            library,
            "sources",
            "parse",
            json=request.model_dump(),
        )
        return SourceParseResponse.model_validate_json(response.content)

    # --- Doctor ----------------------------------------------------------------

    def list_doctor_checks(self, library: str) -> DoctorChecksResponse:
        """List all available doctor checks."""

        response = self._request("GET", "libraries", library, "doctor")
        return DoctorChecksResponse.model_validate_json(response.content)

    def run_doctor(
        self,
        library: str,
        checks: list[str] | None = None,
        query: str | None = None,
        fix: bool = False,
        git: bool | None = None,
    ) -> DoctorResponse:
        """Run doctor checks on documents."""

        params: dict[str, Any] = _add_write_flags(git=git)
        if checks:
            params["checks"] = checks
        if query is not None:
            params["query"] = query
        if fix:
            params["fix"] = "true"

        response = self._request("POST", "libraries", library, "doctor", params=params)
        return DoctorResponse.model_validate_json(response.content)

    # --- Config ----------------------------------------------------------------

    def get_config(self, library: str) -> ConfigResponse:
        """Get the operative configuration for a library."""

        response = self._request("GET", "libraries", library, "config")
        config = ConfigResponse.model_validate_json(response.content)

        for section in config.sections.values():
            for key, value in list(section.items()):
                if isinstance(value, dict) and "__format_pattern__" in value:
                    raw = value["__format_pattern__"]
                    if isinstance(raw, list) and len(raw) == 2:
                        section[key] = FormatPattern(raw[0], raw[1])

        return config

    # --- Cache -----------------------------------------------------------------

    def clear_cache(
        self,
        library: str,
        mode: Literal["reset", "clear"] = "reset",
    ) -> None:
        """Clear and optionally rebuild the library cache."""
        self._request("DELETE", "libraries", library, "cache", params={"mode": mode})

    # --- Capabilities ----------------------------------------------------------

    def get_capabilities(self) -> CapabilitiesResponse:
        """Get the capabilities offered by the server."""
        response = self._request("GET", "capabilities")
        return CapabilitiesResponse.model_validate_json(response.content)

    # --- Health ----------------------------------------------------------------

    def get_health(self) -> HealthResponse:
        """Get the server's health status."""
        response = self._request("GET", "health")
        return HealthResponse.model_validate_json(response.content)


default_client = Client()
