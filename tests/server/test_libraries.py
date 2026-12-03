"""Tests for the /libraries and /libraries/{library} endpoints."""

from __future__ import annotations

import pathlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest
    from fastapi.testclient import TestClient

    from papis.testing import TemporaryConfiguration

from tests.server.conftest import create_test_document

# =============================================================================
# GET /libraries
# =============================================================================


def test_list_libraries(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """GET .../libraries returns all libraries with only names."""
    import papis.config

    papis.config.set("server-local-mode", False)

    response = client.get("/api/v1/libraries")

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["libraries"], list)
    assert len(data["libraries"]) == 1
    assert data["libraries"][0]["name"] == "test"
    # path is None in non-local mode
    assert data["libraries"][0]["path"] is None


def test_list_libraries_includes_path_in_local_mode(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """GET .../libraries includes paths in local mode (the default)."""

    response = client.get("/api/v1/libraries")

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["libraries"][0]["path"], str)
    assert data["libraries"][0]["path"]


# =============================================================================
# GET /libraries/{library}
# =============================================================================


def test_get_library(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """GET .../libraries/{library} returns the library with only its name."""
    import papis.config

    papis.config.set("server-local-mode", False)

    response = client.get("/api/v1/libraries/test")

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "test"
    # path is None in non-local mode
    assert data["path"] is None


def test_get_library_includes_path_in_local_mode(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """GET .../libraries/{library} includes the path in local mode (the default)."""

    response = client.get("/api/v1/libraries/test")

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["path"], str)
    assert data["path"]


def test_get_library_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../libraries/{library} returns 404 for a non-existent library."""

    response = client.get("/api/v1/libraries/nonexistent")

    assert response.status_code == 404


def test_get_library_rejects_path(
    client: TestClient,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A directory path cannot be used as a library name."""
    (tmp_path / "not-a-library").mkdir()
    monkeypatch.chdir(tmp_path)

    response = client.get("/api/v1/libraries/not-a-library")

    assert response.status_code == 404
    assert response.json()["type"] == "/errors/library-not-found"


def test_get_library_missing_directory(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../libraries/{library} returns 200 for a library whose directory is gone."""
    import papis.config

    lib_path = pathlib.Path(tmp_config.tmpdir) / "ghost-dir"
    assert not lib_path.exists()
    papis.config.get_configuration()["ghost"] = {"dir": str(lib_path)}

    response = client.get("/api/v1/libraries/ghost")

    assert response.status_code == 200
    assert response.json()["name"] == "ghost"
    assert not lib_path.exists()


def test_get_library_missing_directory_hides_path(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../libraries/{library} hides the path of a missing library remotely."""
    import papis.config

    papis.config.set("server-local-mode", False)

    lib_path = pathlib.Path(tmp_config.tmpdir) / "ghost-dir"
    assert not lib_path.exists()
    papis.config.get_configuration()["ghost"] = {"dir": str(lib_path)}

    response = client.get("/api/v1/libraries/ghost")

    assert response.status_code == 200
    assert response.json()["path"] is None


# =============================================================================
# GET /libraries/{library}/subfolders
# =============================================================================


def test_list_subfolders_empty(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../subfolders returns only '.' when library has no documents."""

    response = client.get("/api/v1/libraries/test/subfolders")

    assert response.status_code == 200
    data = response.json()
    assert data == {"subfolders": ["."]}


def test_list_subfolders_root_only(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../subfolders returns only '.' when all docs are at root."""

    create_test_document(client, path="doc-a", title="Doc A")
    create_test_document(client, path="doc-b", title="Doc B")

    response = client.get("/api/v1/libraries/test/subfolders")

    assert response.status_code == 200
    data = response.json()
    assert data == {"subfolders": ["."]}


def test_list_subfolders_nested(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../subfolders returns parent directories of all documents."""

    create_test_document(
        client, path="physics/relativity/doc1", title="Relativity Paper"
    )
    create_test_document(client, path="physics/doc2", title="Quantum Paper")
    create_test_document(client, path="math/doc3", title="Topology Paper")
    create_test_document(client, path="root-doc", title="Root Doc")

    response = client.get("/api/v1/libraries/test/subfolders")

    assert response.status_code == 200
    data = response.json()
    assert data == {"subfolders": [".", "math", "physics", "physics/relativity"]}


def test_list_subfolders_sorted(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../subfolders returns results in sorted order."""

    create_test_document(client, path="zebra/alpha", title="Zebra Alpha")
    create_test_document(client, path="alpha/beta", title="Alpha Beta")
    create_test_document(client, path="physics/gamma", title="Physics Gamma")

    response = client.get("/api/v1/libraries/test/subfolders")

    assert response.status_code == 200
    data = response.json()
    subfolders = data["subfolders"]
    assert subfolders == sorted(subfolders)
    assert subfolders[0] == "."
    assert "alpha" in subfolders
    assert "physics" in subfolders
    assert "zebra" in subfolders


def test_list_subfolders_library_not_found(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """GET .../subfolders returns 404 for a non-existent library."""

    response = client.get("/api/v1/libraries/nonexistent/subfolders")

    assert response.status_code == 404


def test_list_subfolders_missing_directory(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """GET .../subfolders lists '.' for a library whose directory is gone."""
    import papis.config

    lib_path = pathlib.Path(tmp_config.tmpdir) / "ghost-dir"
    assert not lib_path.exists()
    papis.config.get_configuration()["ghost"] = {"dir": str(lib_path)}

    response = client.get("/api/v1/libraries/ghost/subfolders")

    assert response.status_code == 200
    assert response.json() == {"subfolders": ["."]}
