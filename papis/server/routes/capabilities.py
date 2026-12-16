"""Server capabilities endpoint."""

from __future__ import annotations

from fastapi import APIRouter

import papis.config
from papis.server.models import CapabilitiesResponse, ServerCapabilities

router = APIRouter(tags=["Capabilities"])


@router.get("/capabilities", response_model=CapabilitiesResponse)
async def get_capabilities() -> CapabilitiesResponse:
    """Get the server's capabilities."""
    return CapabilitiesResponse(
        capabilities=ServerCapabilities(
            filesystem_access=bool(papis.config.getboolean("server-local-mode")),
        ),
    )
