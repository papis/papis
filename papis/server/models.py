"""Pydantic models for API request and response bodies."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    create_model,
    model_serializer,
)

from papis.document import get_document_field_types

# NOTE: We use these in pydantic models at runtime
from papis.sources.dispatch import Status  # ruff: ignore[typing-only-first-party-import]
from papis.sources.handler import (  # ruff: ignore[typing-only-first-party-import]
    Capability,
    LookupItemKind,
)
from papis.sources.search import DEFAULT_MAX_RESULTS


class ProblemResponse(BaseModel):
    """RFC 7807 problem detail object, used as the top-level error response body.

    There is no wrapping ``{"detail": ...}`` envelope — the problem detail
    *is* the response.
    """

    type: str = Field(
        description=(
            "Machine-readable identifier for the error condition"
            " (e.g. ``/errors/document_not_found``)."
        )
    )
    title: str = Field(
        description="Short, human-readable summary of the problem type"
        " (e.g. ``Resource not found``)."
    )
    status: int = Field(description="HTTP status code (e.g. ``404``).")
    detail: str = Field(
        description=(
            "Human-readable explanation specific to this occurrence of the problem."
        )
    )
    context: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional key/value pairs identifying the resource(s) involved (e.g."
            " ``library``, ``id``, ``file``)."
        ),
    )


class _StrippedModel(BaseModel):
    """Base model that omits ``None`` fields from serialized output."""

    @model_serializer(mode="wrap")
    def _strip_none(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        return {k: v for k, v in data.items() if v is not None}


class ServerCapabilities(BaseModel):
    """Capabilities advertised by the server."""

    filesystem_access: bool = Field(
        description="Whether clients may access the server's filesystem."
    )


class CapabilitiesResponse(BaseModel):
    """Server capabilities response."""

    capabilities: ServerCapabilities = Field(
        description="Features and permissions offered by the server."
    )


class HealthResponse(BaseModel):
    """Server health check response."""

    status: str = Field(description="Server health status.")


def _document_field_definitions() -> dict[str, Any]:
    """Field definitions for the document models.

    Each field is optional (``T | None``) and unset by default so that partial
    updates and sparse creations are allowed. Document metadata keys mirror
    the ``info.yaml`` fields.
    """
    key_types = get_document_field_types()
    return {name: (field_type | None, None) for name, field_type in key_types.items()}


if TYPE_CHECKING:

    class DocumentMetadataInput(BaseModel):
        model_config = ConfigDict(extra="allow")

else:
    DocumentMetadataInput = create_model(
        "DocumentMetadataInput",
        **_document_field_definitions(),
        __config__=ConfigDict(extra="allow"),
        __doc__=(
            "Document metadata for create/update requests.\n\n"
            "Only the known fields listed below are type-checked. Additional"
            " fields are accepted. All fields are optional."
        ),
    )


class DocumentRequest(BaseModel):
    """Request body for ``PATCH /documents/{id}``."""

    metadata: DocumentMetadataInput | None = Field(
        default=None,
        description="Key/value pairs to merge into the document metadata.",
    )
    folder: str | None = Field(
        default=None,
        description=(
            "New folder path or format pattern (``null`` for the ``add-folder-name``"
            "default)."
        ),
    )
    folder_formatter: str | None = Field(
        default=None,
        description=("Formatter for ``folder`` (required when ``folder`` is given)."),
    )


class DocumentResponse(BaseModel):
    """A single document with its folder path."""

    metadata: dict[str, Any] = Field(
        description="Document metadata (info.yaml contents)."
    )
    folder: str = Field(
        description="Document folder path relative to the library root.",
    )


class DocumentsResponse(BaseModel):
    """List of documents with their folder paths."""

    total: int = Field(
        description="Total number of matching documents.",
    )
    limit: int | None = Field(
        default=None,
        description="Page size (unlimited if ``null``).",
    )
    offset: int = Field(
        default=0,
        description="Zero-based offset of this page.",
    )
    documents: list[DocumentResponse] = Field(
        description="List of documents, each with metadata and folder.",
    )


class LibraryResponse(BaseModel):
    """Information about a library.

    The library path is only included in local mode.
    """

    name: str = Field(description="Name of the library.")
    path: str | None = Field(default=None, description="Library path.")


class LibrariesResponse(BaseModel):
    """List of libraries."""

    libraries: list[LibraryResponse] = Field(
        description="All libraries known to this server."
    )


class SubfoldersResponse(BaseModel):
    """List of subfolders within a library.

    A sorted list of relative paths (e.g. ``[".", "math", "math/2024", "physics"]``).
    The library root is always included as ``"."``.
    """

    subfolders: list[str] = Field(
        description=("Sorted list of subfolder paths relative to the library root.")
    )


class FileName(BaseModel):
    """Filename of a file attached to the document."""

    name: str = Field(
        description=(
            "Filename of a file attached to the document, relative to the document's"
            " folder."
        )
    )


class FilesResponse(BaseModel):
    """List of files attached to a document."""

    files: list[FileName] = Field(description="Files attached to the document.")


class NotesName(BaseModel):
    """Filename of the notes file attached to the document."""

    name: str = Field(
        description=(
            "Filename of the notes file attached to the document, relative to the"
            " document's folder."
        )
    )


class Citation(_StrippedModel):
    """A citation or cited-by reference (partial document metadata).

    Fields vary by source: entries from the local library database include
    ``papis_id``, while Crossref-only entries do not. All fields are optional
    and additional unknown fields are allowed.
    """

    model_config = ConfigDict(extra="allow")

    papis_id: str | None = None
    doi: str | None = None
    title: str | None = None
    author: str | None = None
    year: int | None = None
    type: str | None = None
    journal: str | None = None
    ref: str | None = None


class CitationsResponse(BaseModel):
    """List of citations for a document."""

    citations: list[Citation] = Field(description="Citation entries.")


class CitedByResponse(BaseModel):
    """List of documents citing a document."""

    cited_by: list[Citation] = Field(
        description="Documents in the library that cite this document."
    )


class ExportFormat(BaseModel):
    """Information about an available export format."""

    name: str = Field(
        description="Identifier to pass as ``format`` to the ``POST /export`` endpoint."
    )
    content_type: str = Field(
        description=(
            "MIME type produced by the exporter (e.g. ``application/x-bibtex``)."
        )
    )


class ExportRequest(BaseModel):
    """Request body for document export."""

    documents: list[dict[str, Any]] = Field(description="Document metadata.")


class ExportFormatsResponse(BaseModel):
    """List of available export formats."""

    formats: list[ExportFormat] = Field(description="Available export formats.")


class SourceInfo(BaseModel):
    """Information about a source."""

    name: str = Field(description="Name of the source.")
    capabilities: list[Capability] = Field(
        description=("Supported capabilities: ``lookup``, ``search`` and/or ``parse``.")
    )
    search_fields: list[str] = Field(
        description=(
            "Fields accepted as ``filters`` by the ``search`` capability. Empty for"
            " sources that only support free-text queries."
        )
    )


class SourcesResponse(BaseModel):
    """List of available sources."""

    sources: list[SourceInfo] = Field(description="Available sources.")


class QueryResult(BaseModel):
    """The outcome of querying one source."""

    source: str = Field(description="Name of the source that provided the response.")
    priority: int = Field(
        description=(
            "This source's priority. When merging documents, higher priority wins."
        )
    )
    status: Status = Field(
        description=(
            "Outcome of the run: ``ok``, ``no_result`` (ran but found nothing),"
            " ``no_match`` (cannot use the input), ``match_failed`` (matching"
            " failed), or ``failed`` (the source failed)."
        )
    )
    message: str | None = Field(default=None, description="Elaboration of ``status``.")


class FileReference(BaseModel):
    """A reference to a file associated with a document."""

    url: str | None = Field(default=None, description="Remote file URL.")
    path: str | None = Field(
        default=None,
        description=(
            "Local file path. Only produced by custom legacy importer and downloader"
            " plugins. Requires ``server-local-mode``."
        ),
    )
    filename: str | None = Field(default=None, description="Suggested file name.")
    extension: str | None = Field(
        default=None,
        description="Expected remote file extension.",
    )


class SourceFollowup(BaseModel):
    """A request for further evidence."""

    url: str = Field(description="URL of the metadata to download.")
    format: str = Field(
        description="Name of the source handler that should handle the content."
    )
    priority: int = Field(description="Priority of the handled result when folded in.")


class LookupResult(QueryResult):
    """A lookup result for one source."""

    metadata: dict[str, Any] | None = Field(
        default=None,
        description="Document metadata.",
    )
    file_references: list[FileReference] = Field(
        default_factory=list,
        description="Files associated with the document.",
    )
    followup: SourceFollowup | None = Field(
        default=None,
        description="Request for further evidence.",
    )


class SourceLookupRequest(BaseModel):
    """Request body for ``POST /sources/lookup``."""

    input: str = Field(
        default="",
        description=(
            "Raw user input. Can be a URL, an identifier, a filename or arbitrary text."
        ),
    )
    kind: LookupItemKind | None = Field(
        default=None,
        description=(
            "What ``input`` refers to. Set to ``file`` or ``webpage``, or omit when it"
            " is just text."
        ),
    )
    content: str | None = Field(
        default=None,
        description=(
            "Text of the item. ``file`` content or a ``webpage``'s HTML. Omit"
            " otherwise."
        ),
    )
    fields: dict[str, str] = Field(
        default_factory=dict,
        description="Metadata fields (in particular, identifiers).",
    )
    sources: list[str] | None = Field(
        default=None,
        description=("Sources to use. Omit to use all."),
    )


class SourceLookupResponse(BaseModel):
    """Response body for ``POST /sources/lookup``."""

    results: list[LookupResult] = Field(
        description=("One result per source, in ascending ``priority``.")
    )


class DocumentsResult(QueryResult):
    """A search or parse result for one source."""

    documents: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Document metadata.",
    )


class SourceSearchRequest(BaseModel):
    """Request body for ``POST /sources/search``."""

    query: str = Field(default="", description="Free-text query string.")
    filters: dict[str, list[str]] = Field(
        default_factory=dict,
        description=(
            "Constraints on document fields: a field name mapped to one or more values"
            " constraining search results."
        ),
    )
    sources: list[str] | None = Field(
        default=None,
        description=("Sources to use. Omit to use all."),
    )
    max_results: int = Field(
        default=DEFAULT_MAX_RESULTS,
        ge=1,
        description="Maximum number of results per source.",
    )


class SourceSearchResponse(BaseModel):
    """Response body for ``POST /sources/search``."""

    results: list[DocumentsResult] = Field(description="One result per source.")


class SourceParseRequest(BaseModel):
    """Request body for ``POST /sources/parse``."""

    content: str = Field(default="", description="Text to parse.")
    sources: list[str] | None = Field(
        default=None,
        description=("Sources to use. Omit to use all."),
    )


class SourceParseResponse(BaseModel):
    """Response body for ``POST /sources/parse``."""

    results: list[DocumentsResult] = Field(description="One result per source.")


class ConfigResponse(BaseModel):
    """Configuration values for a library, grouped by section.

    Values are the *operative* ones (defaults merged with user config) for the
    requested library. Sensitive keys are filtered out.
    """

    sections: dict[str, dict[str, Any]] = Field(
        description="Mapping of section name to its key/value pairs."
    )


class DoctorError(BaseModel):
    """A single issue found by a doctor check."""

    name: str = Field(description="Name of the check that produced this error.")
    message: str = Field(description="Human-readable description of the problem.")
    payload: str = Field(
        description="String representation of the offending value or document key."
    )
    fix_available: bool = Field(description="Whether this check offers an auto-fixer.")
    fixed: bool = Field(description="Whether the auto-fixer was applied.")


class DoctorCheck(BaseModel):
    """An available Doctor check."""

    name: str = Field(description="Doctor check name.")


class DoctorResponse(BaseModel):
    """Result of running doctor checks."""

    results: dict[str, list[DoctorError]] = Field(
        description=(
            "Mapping of document ``papis_id`` to the issues found for that document."
        )
    )


class DoctorChecksResponse(BaseModel):
    """List of available doctor checks."""

    checks: list[DoctorCheck] = Field(
        description="Names of all available doctor checks."
    )
