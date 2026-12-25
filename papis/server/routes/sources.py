"""Source handler endpoints.

Provides the ``lookup``, ``search``, and ``parse`` flows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Body, Path

import papis.config
import papis.sources.handler
from papis.server import exceptions
from papis.server.models import (
    DocumentsResult,
    FileReference,
    LookupResult,
    SourceFollowup,
    SourceInfo,
    SourceLookupRequest,
    SourceLookupResponse,
    SourceParseRequest,
    SourceParseResponse,
    SourceSearchRequest,
    SourceSearchResponse,
    SourcesResponse,
)
from papis.server.routes.libraries import library_router
from papis.sources.handler import LookupInput, ParseInput, SearchInput
from papis.sources.lookup import lookup
from papis.sources.parse import parse
from papis.sources.search import search

if TYPE_CHECKING:
    from collections.abc import Sequence

    from papis.sources.parse import ParseResult
    from papis.sources.search import SearchResult


def _to_documents_results(
    results: Sequence[SearchResult | ParseResult],
) -> list[DocumentsResult]:
    """Convert search or parse results to API results."""
    return [
        DocumentsResult(
            source=result.source,
            priority=result.priority,
            status=result.status,
            message=result.message,
            documents=result.documents,
        )
        for result in results
    ]


def _validate_sources(sources: Sequence[str] | None) -> None:
    """Check whether sources exist.

    :raises ResourceNotFoundError: If any source name is unknown.
    """
    unknown = sorted(
        name
        for name in sources or ()
        if papis.sources.handler.registry.get(name) is None
    )
    if unknown:
        raise exceptions.ResourceNotFoundError(
            f"Source(s) not found: {', '.join(unknown)}",
            type=exceptions.ErrorCode.SOURCE_NOT_FOUND,
            context={"sources": unknown},
        )


@library_router.get(
    "/sources",
    tags=["Sources"],
    response_model=SourcesResponse,
    responses=exceptions.ResourceNotFoundError.responses(
        types=[exceptions.ErrorCode.LIBRARY_NOT_FOUND]
    ),
)
async def list_sources(
    library: Annotated[str, Path(description="Library name")],
) -> SourcesResponse:
    """List available sources."""
    return SourcesResponse(
        sources=[
            SourceInfo(
                name=handler.name,
                capabilities=sorted(handler.capabilities),
                search_fields=list(handler.search_fields),
            )
            for handler in sorted(
                papis.sources.handler.registry, key=lambda handler: handler.name
            )
        ]
    )


@library_router.post(
    "/sources/lookup",
    tags=["Sources"],
    response_model=SourceLookupResponse,
    # TODO: check if all exceptions are correctly listed for all endpoints in this file
    responses={
        **exceptions.ResourceNotFoundError.responses(
            types=[
                exceptions.ErrorCode.LIBRARY_NOT_FOUND,
                exceptions.ErrorCode.SOURCE_NOT_FOUND,
            ]
        ),
        **exceptions.BadRequestError.responses(
            types=[exceptions.ErrorCode.EMPTY_REQUEST]
        ),
    },
)
async def lookup_document(
    library: Annotated[str, Path(description="Library name")],
    body: Annotated[SourceLookupRequest, Body(description="Evidence for the lookup")],
) -> SourceLookupResponse:
    """Look up a document.

    Clients send evidence (raw input, file/web page content, and extracted metadata) and
    the server selects sources and fetches metadata. Some sources emit follow-up
    requests, which are requests for further evidence. Clients should fetch the evidence
    and submit it to the server for lookup.

    Since a single source's failure don't stop metadata fetching from other sources,
    failures specific to a source are reported in a result's ``status``, not as a
    request error.
    """
    _validate_sources(body.sources)

    evidence = LookupInput(
        input=body.input,
        kind=body.kind,
        content=body.content,
        fields=body.fields,
    )
    try:
        results = lookup(evidence, sources=body.sources)
    except ValueError as exc:
        # NOTE: ValueError can only mean empty request here since we check for unknown
        # sources independently.
        raise exceptions.BadRequestError(
            str(exc), type=exceptions.ErrorCode.EMPTY_REQUEST
        ) from exc

    return SourceLookupResponse(
        results=[
            LookupResult(
                source=result.source,
                priority=result.priority,
                status=result.status,
                message=result.message,
                metadata=result.document,
                file_references=[
                    FileReference(
                        url=file.url,
                        path=file.path
                        if papis.config.getboolean("server-local-mode")
                        else None,
                        filename=file.filename,
                        extension=file.extension,
                    )
                    for file in result.files
                ],
                followup=(
                    SourceFollowup(
                        url=result.followup.url,
                        format=result.followup.format,
                        priority=result.followup.priority,
                    )
                    if result.followup is not None
                    else None
                ),
            )
            for result in results
        ]
    )


@library_router.post(
    "/sources/search",
    tags=["Sources"],
    response_model=SourceSearchResponse,
    responses={
        **exceptions.ResourceNotFoundError.responses(
            types=[
                exceptions.ErrorCode.LIBRARY_NOT_FOUND,
                exceptions.ErrorCode.SOURCE_NOT_FOUND,
            ]
        ),
        **exceptions.BadRequestError.responses(
            types=[exceptions.ErrorCode.EMPTY_REQUEST]
        ),
    },
)
async def search_sources(
    library: Annotated[str, Path(description="Library name")],
    body: Annotated[SourceSearchRequest, Body(description="Query to search for")],
) -> SourceSearchResponse:
    """Search for documents."""
    _validate_sources(body.sources)

    query = SearchInput(input=body.query, filters=body.filters)
    try:
        results = search(query, sources=body.sources, max_results=body.max_results)
    except ValueError as exc:
        # NOTE: ValueError can only mean empty request here since we check for unknown
        # sources independently.
        raise exceptions.BadRequestError(
            str(exc), type=exceptions.ErrorCode.EMPTY_REQUEST
        ) from exc

    return SourceSearchResponse(results=_to_documents_results(results))


@library_router.post(
    "/sources/parse",
    tags=["Sources"],
    response_model=SourceParseResponse,
    responses={
        **exceptions.ResourceNotFoundError.responses(
            types=[
                exceptions.ErrorCode.LIBRARY_NOT_FOUND,
                exceptions.ErrorCode.SOURCE_NOT_FOUND,
            ]
        ),
        **exceptions.BadRequestError.responses(
            types=[exceptions.ErrorCode.EMPTY_REQUEST]
        ),
    },
)
async def parse_content(
    library: Annotated[str, Path(description="Library name")],
    body: Annotated[SourceParseRequest, Body(description="Content to parse")],
) -> SourceParseResponse:
    """Parse metadata formats into documents."""
    _validate_sources(body.sources)

    try:
        results = parse(ParseInput(content=body.content), sources=body.sources)
    except ValueError as exc:
        # NOTE: ValueError can only mean empty request here since we check for unknown
        # sources independently.
        raise exceptions.BadRequestError(
            str(exc), type=exceptions.ErrorCode.EMPTY_REQUEST
        ) from exc

    return SourceParseResponse(results=_to_documents_results(results))
