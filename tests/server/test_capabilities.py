from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

    from papis.testing import TemporaryConfiguration


# =============================================================================
# GET /capabilities
# =============================================================================


def test_capabilities_filesystem_access(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../capabilities reports the default local mode."""
    response = client.get("/api/v1/capabilities")
    assert response.status_code == 200
    assert response.json() == {"capabilities": {"filesystem_access": True}}


def test_capabilities_remote_mode(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../capabilities filesystem_access follows the server's setting."""
    import papis.config

    papis.config.set("server-local-mode", False)

    response = client.get("/api/v1/capabilities")
    assert response.status_code == 200
    assert response.json() == {"capabilities": {"filesystem_access": False}}
