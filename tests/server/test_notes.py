from __future__ import annotations

import json
import os
import stat
import sys
from io import BytesIO
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

    from papis.testing import TemporaryConfiguration

from tests.server.conftest import create_test_document

# =============================================================================
# GET /libraries/{library}/documents/{id}/notes
# =============================================================================


def test_download_notes_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../notes returns 404 for document with no notes."""

    papis_id, _ = create_test_document(client)

    response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    assert response.status_code == 404


# =============================================================================
# POST /libraries/{library}/documents/{id}/notes
# =============================================================================


def test_add_notes(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """POST .../notes adds a notes file to a document."""

    papis_id, path = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )

    assert response.status_code == 201
    assert response.json()["name"] == "notes.tex"

    # Verify on disk
    notes_path = os.path.join(tmp_config.libdir, path, "notes.tex")
    assert os.path.exists(notes_path)


@pytest.mark.parametrize("empty_upload", [False, True], ids=["absent", "empty"])
def test_add_notes_with_template(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
    empty_upload: bool,
) -> None:
    """POST .../notes generates content from template for absent and empty upload."""
    import papis.config

    papis_id, path = create_test_document(client, title="Template Test Document")

    # Create a template file
    template_path = os.path.join(tmp_config.tmpdir, "notes.tmpl")
    with open(template_path, "w", encoding="utf-8") as f:
        f.write("Title: {doc[title]}")
    papis.config.set("notes-template", template_path)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files=(
            {"file_upload": ("notes.tex", BytesIO(b""), "text/plain")}
            if empty_upload
            else None
        ),
    )

    assert response.status_code == 201
    assert response.json()["name"] == "notes.tex"

    # Verify on disk
    notes_path = os.path.join(tmp_config.libdir, path, "notes.tex")
    assert os.path.exists(notes_path)
    with open(notes_path, encoding="utf-8") as f:
        content = f.read()
    assert content == "Title: Template Test Document"


def test_add_notes_format_pattern_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../notes resolves a filename pattern with its formatter."""
    papis_id, path = create_test_document(client, title="Formatter Note")

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        data={
            "filename": "{{ doc.title | lower | replace(' ', '-') }}.md",
            "filename_formatter": "jinja2",
        },
    )

    assert response.status_code == 201
    assert response.json()["name"] == "formatter-note.md"
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "formatter-note.md"))


def test_add_notes_with_pattern_missing_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../notes rejects a filename pattern without a formatter."""
    papis_id, _ = create_test_document(client, title="Missing Formatter")

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        data={"filename": "{{ doc.title | lower | replace(' ', '-') }}.md"},
    )

    assert response.status_code == 400
    data = response.json()
    assert data["type"] == "/errors/missing-field"
    assert data["context"] == {"fields": ["filename_formatter"]}


def test_add_notes_unknown_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../notes rejects an unknown formatter."""
    papis_id, _ = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        data={"filename": "new.md", "filename_formatter": "not-a-formatter"},
    )

    assert response.status_code == 400
    assert response.json()["type"] == "/errors/unknown-formatter"


def test_add_notes_when_exists(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../notes fails if document already has notes."""

    papis_id, _ = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )
    assert response.status_code == 201

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )
    assert response.status_code == 409


def test_add_notes_file_already_on_disk(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../notes adds suffix to avoid clash with a file already on disk."""

    papis_id, doc_path = create_test_document(client)

    file_on_disk = os.path.join(tmp_config.libdir, doc_path, "notes.tex")
    with open(file_on_disk, "w", encoding="utf-8") as f:
        f.write("existing content")

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )
    assert response.status_code == 201
    assert response.json()["name"] == "notes-a.tex"
    with open(file_on_disk, encoding="utf-8") as f:
        assert f.read() == "existing content"

    new_notes_path = os.path.join(tmp_config.libdir, doc_path, "notes-a.tex")
    assert os.path.exists(new_notes_path)


def test_add_notes_nested_name_rejected(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../notes rejects filenames containing subdirectories."""

    papis_id, _ = create_test_document(
        client, path="nested-notes-name", title="Nested Notes Name"
    )

    overrides = {"settings": {"doc-paths-extra-chars": "/"}}
    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        data={"filename": "sub/notes.md", "filename_formatter": "python"},
        headers={"X-Papis-Config-Override": json.dumps(overrides)},
    )

    assert response.status_code == 400
    assert response.json()["type"] == "/errors/invalid-name"


def test_add_notes_with_name_and_content(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../notes accepts an explicit filename and uploaded content."""

    papis_id, path = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        data={"filename": "my!! note.md", "filename_formatter": "python"},
        files={"file_upload": ("ignored.md", BytesIO(b"# My note"), "text/markdown")},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "my-note.md"

    notes_path = os.path.join(tmp_config.libdir, path, "my-note.md")
    assert os.path.exists(notes_path)
    with open(notes_path, encoding="utf-8") as f:
        assert f.read() == "# My note"


def test_add_notes_with_content_without_name(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../notes gives uploaded content the notes-name filename."""

    papis_id, path = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("ignored.md", BytesIO(b"# Note"), "text/markdown")},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "notes.tex"

    notes_path = os.path.join(tmp_config.libdir, path, "notes.tex")
    assert os.path.exists(notes_path)
    with open(notes_path, encoding="utf-8") as f:
        assert f.read() == "# Note"


def test_add_notes_with_content_conflict(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../notes adds a suffix to avoid clashes with other files."""

    papis_id, doc_path = create_test_document(client)

    file_on_disk = os.path.join(tmp_config.libdir, doc_path, "notes.tex")
    with open(file_on_disk, "w", encoding="utf-8") as f:
        f.write("existing content")

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("ignored.tex", BytesIO(b"# Note"), "text/plain")},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "notes-a.tex"
    with open(file_on_disk, encoding="utf-8") as f:
        assert f.read() == "existing content"

    new_notes_path = os.path.join(tmp_config.libdir, doc_path, "notes-a.tex")
    with open(new_notes_path, encoding="utf-8") as f:
        assert f.read() == "# Note"


def test_add_notes_name_conflict(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../notes with explicit notes name adds suffix to avoid clashes."""

    papis_id, doc_path = create_test_document(client)

    file_on_disk = os.path.join(tmp_config.libdir, doc_path, "notes-clash.md")
    with open(file_on_disk, "w", encoding="utf-8") as f:
        f.write("some content")

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        data={"filename": "notes-clash.md", "filename_formatter": "python"},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "notes-clash-a.md"
    with open(file_on_disk, encoding="utf-8") as f:
        assert f.read() == "some content"

    new_notes_path = os.path.join(tmp_config.libdir, doc_path, "notes-clash-a.md")
    assert os.path.exists(new_notes_path)
    assert os.path.getsize(new_notes_path) == 0


def test_document_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """Endpoints return 404 when document doesn't exist."""

    response = client.post("/api/v1/libraries/test/documents/nonexistent-id/notes")
    assert response.status_code == 404


# =============================================================================
# GET /libraries/{library}/documents/{id}/notes  (download)
# =============================================================================


def test_download_notes(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """GET .../notes downloads the notes file."""

    papis_id, _ = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"# My Notes"), "text/markdown")},
    )

    response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    assert response.status_code == 200
    assert response.content == b"# My Notes"


# =============================================================================
# PUT /libraries/{library}/documents/{id}/notes
# =============================================================================


def test_replace_notes(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """PUT .../notes replaces the notes file content."""

    papis_id, _ = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={
            "file_upload": ("notes.tex", BytesIO(b"Original content"), "text/markdown")
        },
    )

    response = client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={
            "file_upload": ("notes.tex", BytesIO(b"Updated content"), "text/markdown")
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "notes.tex"

    download = client.get(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    assert download.content == b"Updated content"


@pytest.mark.skipif(
    sys.platform == "win32", reason="Windows has no POSIX permission bits"
)
def test_notes_file_mode(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PUT .../notes keeps mode when replacing notes."""

    papis_id, doc_path = create_test_document(client)

    response = client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    assert response.status_code == 201

    notes_path = os.path.join(tmp_config.libdir, doc_path, "notes.tex")
    os.chmod(notes_path, 0o600)

    response = client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"other"), "text/plain")},
    )
    assert response.status_code == 200
    assert stat.S_IMODE(os.stat(notes_path).st_mode) == 0o600


def test_replace_notes_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PUT .../notes returns 404 for document with no notes."""

    papis_id, _ = create_test_document(client)

    response = client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"Content"), "text/markdown")},
    )

    assert response.status_code == 404


def test_add_notes_unusable_name_pattern(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../notes returns 400 when the notes-name pattern yields no name."""
    import papis.config

    papis_id, _ = create_test_document(client)
    papis.config.set("notes-name", "!!!")

    response = client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    assert response.status_code == 400
    data = response.json()
    assert data["type"] == "/errors/missing-field"
    assert data["context"] == {"fields": ["filename"]}


# =============================================================================
# DELETE /libraries/{library}/documents/{id}/notes
# =============================================================================


def test_delete_notes(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """DELETE .../notes removes the notes file from a document."""

    papis_id, path = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"Content"), "text/markdown")},
    )

    notes_path = os.path.join(tmp_config.libdir, path, "notes.tex")
    assert os.path.exists(notes_path)

    response = client.delete(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )
    assert response.status_code == 204

    get_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    assert get_response.status_code == 404

    # Verify on disk
    assert not os.path.exists(notes_path)


def test_delete_notes_missing_on_disk(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """DELETE .../notes cleans up metadata even when notes are gone from disk."""

    papis_id, doc_path = create_test_document(
        client, path="delete-stale-note", title="Delete Stale Note"
    )

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )
    os.unlink(os.path.join(tmp_config.libdir, doc_path, "notes.tex"))

    response = client.delete(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )
    assert response.status_code == 204

    get_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    assert get_response.status_code == 404


def test_delete_notes_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """DELETE .../notes returns 404 for document with no notes."""

    papis_id, _ = create_test_document(client)

    response = client.delete(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )

    assert response.status_code == 404


# =============================================================================
# PATCH /libraries/{library}/documents/{id}/notes
# =============================================================================


def test_rename_notes(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """PATCH .../notes renames the notes file."""

    papis_id, path = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"Content"), "text/markdown")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={"filename": "new.md", "filename_formatter": "python"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "new.md"

    # Verify on disk
    old_file = os.path.join(tmp_config.libdir, path, "notes.tex")
    new_file = os.path.join(tmp_config.libdir, path, "new.md")
    assert not os.path.exists(old_file)
    assert os.path.exists(new_file)


def test_rename_notes_format_pattern_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """PATCH .../notes resolves a filename pattern with its formatter."""
    papis_id, path = create_test_document(client, title="Formatter Note")
    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={
            "filename": "{{ doc.title | lower | replace(' ', '-') }}.md",
            "filename_formatter": "jinja2",
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "formatter-note.md"
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "formatter-note.md"))
    assert not os.path.exists(os.path.join(tmp_config.libdir, path, "notes.tex"))


def test_rename_notes_with_pattern_missing_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """PATCH .../notes rejects a filename pattern without a formatter."""
    papis_id, path = create_test_document(client, title="Missing Formatter")
    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={"filename": "{{ doc.title | lower | replace(' ', '-') }}.md"},
    )

    assert response.status_code == 400
    data = response.json()
    assert data["type"] == "/errors/missing-field"
    assert data["context"] == {"fields": ["filename_formatter"]}
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "notes.tex"))


def test_rename_notes_unknown_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """PATCH .../notes rejects an unknown formatter and leaves notes in place."""
    papis_id, path = create_test_document(client)
    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={"filename": "new.md", "filename_formatter": "not-a-formatter"},
    )

    assert response.status_code == 400
    assert response.json()["type"] == "/errors/unknown-formatter"
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "notes.tex"))
    assert not os.path.exists(os.path.join(tmp_config.libdir, path, "new.md"))


def test_rename_notes_self_rename(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../notes returns the same name when renaming to itself."""

    papis_id, path = create_test_document(client)

    content = b"Original note content"
    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(content), "text/markdown")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={"filename": "notes.tex", "filename_formatter": "python"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "notes.tex"

    # Verify on disk
    file_path = os.path.join(tmp_config.libdir, path, "notes.tex")
    assert os.path.exists(file_path)
    with open(file_path, "rb") as f:
        assert f.read() == content


def test_rename_notes_body_wins_over_config(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """PATCH .../notes explicit body takes priority over notes-name config."""
    import papis.config

    papis_id, _ = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"Content"), "text/plain")},
    )

    papis.config.set("notes-name", "config-note.tex")

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={"filename": "body-wins.tex", "filename_formatter": "python"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "body-wins.tex"


def test_rename_notes_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../notes returns 404 for document with no notes."""

    papis_id, _ = create_test_document(client)

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={"filename": "new.md", "filename_formatter": "python"},
    )

    assert response.status_code == 404


def test_rename_notes_path_normalization(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../notes normalizes special characters in new filename."""

    papis_id, path = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"Content"), "text/markdown")},
    )

    old_file = os.path.join(tmp_config.libdir, path, "notes.tex")
    assert os.path.exists(old_file)

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={
            "filename": "new!!note<>with/special*chars.md",
            "filename_formatter": "python",
        },
    )
    assert response.status_code == 200
    assert response.json()["name"] == "new-note-with-special-chars.md"

    # Verify on disk
    new_file = os.path.join(tmp_config.libdir, path, "new-note-with-special-chars.md")
    assert os.path.exists(new_file)
    assert not os.path.exists(old_file)


def test_rename_notes_conflict(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../notes returns 409 when the target filename already exists."""

    papis_id, doc_path = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
    )
    assert response.status_code == 201
    client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"First notes"), "text/markdown")},
    )

    file_on_disk = os.path.join(tmp_config.libdir, doc_path, "notes-clash.md")
    with open(file_on_disk, "w", encoding="utf-8") as f:
        f.write("some content")

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        json={"filename": "notes-clash.md", "filename_formatter": "python"},
    )
    assert response.status_code == 409
    data = response.json()
    assert data["type"] == "/errors/file-exists"
    assert data["context"] == {"id": papis_id, "file": "notes-clash.md"}

    # Nothing renamed, nothing suffixed
    notes_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    assert notes_response.status_code == 200
    assert notes_response.content == b"First notes"
    with open(file_on_disk, encoding="utf-8") as f:
        assert f.read() == "some content"
    assert not os.path.exists(
        os.path.join(tmp_config.libdir, doc_path, "notes-clash-a.md")
    )


def test_rename_notes_broken_name_pattern(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../notes returns 400 when the notes-name pattern cannot be formatted."""
    import papis.config

    papis_id, path = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    papis.config.set("notes-name", "{nokey}")

    response = client.patch(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    assert response.status_code == 400
    assert response.json()["type"] == "/errors/missing-field"

    # The existing notes file is left untouched.
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "notes.tex"))


# =============================================================================
# ETag headers on mutation endpoints
# =============================================================================


def test_download_notes_etag(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../notes returns an ETag header based on file mtime."""

    papis_id, _ = create_test_document(client)

    # Add a notes file
    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    assert response.status_code == 200
    assert "etag" in response.headers
    etag = response.headers["etag"]
    assert etag.startswith('"')
    assert etag.endswith('"')


def test_download_notes_if_none_match_304(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """If-None-Match matching ETag returns 304."""

    papis_id, _ = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    # First download to get ETag
    r1 = client.get(f"/api/v1/libraries/test/documents/{papis_id}/notes")
    assert r1.status_code == 200
    etag = r1.headers["etag"]

    # Second download with If-None-Match
    r2 = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        headers={"If-None-Match": etag},
    )
    assert r2.status_code == 304


def test_download_notes_if_none_match_mismatch(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """If-None-Match non-matching ETag returns 200 with body."""

    papis_id, _ = create_test_document(client)

    client.post(f"/api/v1/libraries/test/documents/{papis_id}/notes")

    response = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        headers={"If-None-Match": '"0"'},
    )
    assert response.status_code == 200
    assert "etag" in response.headers
