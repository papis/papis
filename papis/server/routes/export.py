"""Exporter export."""

from __future__ import annotations

from typing import Annotated

from fastapi import Body, Path, Query, Response

from papis.document import from_data
from papis.exporters import get_available_exporters, get_exporter_by_name
from papis.server import exceptions
from papis.server.models import ExportFormat, ExportFormatsResponse, ExportRequest
from papis.server.routes.libraries import library_router

_EXPORT_CONTENT_TYPES: dict[str, str] = {
    "json": "application/json",
    "bibtex": "text/x-bibtex",
    "yaml": "application/yaml",
    "csl": "text/plain",
    "typst": "application/yaml",
    "csv": "text/csv",
}
_DEFAULT_CONTENT_TYPE = "text/plain"

_AVAILABLE_FORMATS: set[str] = set(get_available_exporters()) | {"json"}


def _validate_format(name: str) -> None:
    """Validate that the format name is a known exporter.

    :raises BadRequestError: If the format is not in the available exporters.
    """
    if name not in _AVAILABLE_FORMATS:
        valid = ", ".join(sorted(_AVAILABLE_FORMATS))
        raise exceptions.BadRequestError(
            f"Unknown export format '{name}'. Available formats: {valid}",
            type=exceptions.ErrorCode.UNKNOWN_EXPORT_FORMAT,
            context={"format": name},
        )


@library_router.get(
    "/export",
    response_model=ExportFormatsResponse,
    tags=["Export"],
    responses=exceptions.ResourceNotFoundError.responses(
        types=[exceptions.ErrorCode.LIBRARY_NOT_FOUND]
    ),
)
async def list_export_formats(
    library: Annotated[str, Path(description="Library name")],
) -> ExportFormatsResponse:
    """List all available export formats."""
    return ExportFormatsResponse(
        formats=[
            ExportFormat(
                name=name,
                content_type=_EXPORT_CONTENT_TYPES.get(name, _DEFAULT_CONTENT_TYPE),
            )
            for name in sorted(_AVAILABLE_FORMATS)
        ]
    )


@library_router.post(
    "/export",
    tags=["Export"],
    responses={
        **exceptions.ResourceNotFoundError.responses(
            types=[exceptions.ErrorCode.LIBRARY_NOT_FOUND]
        ),
        **exceptions.BadRequestError.responses(
            types=[exceptions.ErrorCode.UNKNOWN_EXPORT_FORMAT]
        ),
    },
)
async def export_documents(
    library: Annotated[str, Path(description="Library name")],
    body: Annotated[ExportRequest, Body(description="Documents to export")],
    format: Annotated[
        str,
        Query(description="Export format, e.g. 'bibtex', 'yaml', 'json'"),
    ],
) -> Response:
    """Export document data to a named format."""
    _validate_format(format)
    docs = body.documents

    documents = [from_data(d) for d in docs]
    content_type = _EXPORT_CONTENT_TYPES.get(format, _DEFAULT_CONTENT_TYPE)
    exporter = get_exporter_by_name(format)
    content = exporter(documents)

    return Response(content=content, media_type=content_type)
