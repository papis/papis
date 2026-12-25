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
# GET /libraries/{library}/documents/{id}/files
# =============================================================================


def test_list_files_empty(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../files returns empty list for document with no files."""

    papis_id, _ = create_test_document(client)

    response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")

    assert response.status_code == 200
    data = response.json()
    assert data == {"files": []}


def test_list_files(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """GET .../files returns list of files in document."""

    papis_id, _ = create_test_document(client)

    response1 = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("file1.pdf", BytesIO(b"Content 1"), "application/pdf")},
    )
    assert response1.status_code == 201
    response2 = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("file2.pdf", BytesIO(b"Content 2"), "application/pdf")},
    )
    assert response2.status_code == 201

    list_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")
    files = list_response.json()["files"]
    assert "file1.pdf" in [f["name"] for f in files]
    assert "file2.pdf" in [f["name"] for f in files]


# =============================================================================
# POST /libraries/{library}/documents/{id}/files
# =============================================================================


def test_add_file(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """POST .../files adds a file to a document."""

    papis_id, path = create_test_document(client)

    file_content = b"Test file content"
    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("test.pdf", BytesIO(file_content), "application/pdf")},
    )

    assert response.status_code == 201

    list_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")
    assert list_response.status_code == 200
    assert "test.pdf" in [f["name"] for f in list_response.json()["files"]]

    # Verify on disk
    file_path = os.path.join(tmp_config.libdir, path, "test.pdf")
    assert os.path.exists(file_path)
    with open(file_path, "rb") as f:
        assert f.read() == file_content


def test_add_file_missing_source(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../files returns 400 when neither file_upload nor link_file is provided."""

    papis_id, _ = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
    )

    assert response.status_code == 400
    data = response.json()
    assert data["type"] == "/errors/missing-field"
    assert "file_upload" in data["context"]["fields"]
    assert "link_file" in data["context"]["fields"]


def test_add_file_path_normalization(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../files normalizes special characters to safe filenames."""

    papis_id, _ = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={
            "file_upload": (
                "test!!file<>with/special*chars.pdf",
                BytesIO(b"Test content"),
                "application/pdf",
            )
        },
    )
    assert response.status_code == 201

    # Verify on disk
    list_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")
    files = list_response.json()["files"]
    # / in filename treated as path separator, only basename preserved
    assert files == [{"name": "special-chars.pdf"}]


def test_add_file_nested_name_rejected(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../files rejects generated names containing subdirectories."""

    papis_id, _ = create_test_document(
        client, path="nested-name-add", title="Some Title"
    )

    overrides = {
        "settings": {
            "doc-paths-extra-chars": "/",
            "add-file-name": "sub/{doc[title]}",
        }
    }
    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("paper.pdf", BytesIO(b"%PDF-1.4\n"), "application/pdf")},
        headers={"X-Papis-Config-Override": json.dumps(overrides)},
    )

    assert response.status_code == 400
    assert response.json()["type"] == "/errors/invalid-name"


def test_add_file_unique_name_suffix(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../files adds suffix to avoid filename clashes."""

    papis_id, _ = create_test_document(client)

    response1 = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={
            "file_upload": ("document.pdf", BytesIO(b"Content 1"), "application/pdf")
        },
    )
    assert response1.status_code == 201
    assert response1.json()["name"] == "document.pdf"

    response2 = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={
            "file_upload": ("document.pdf", BytesIO(b"Content 2"), "application/pdf")
        },
    )
    assert response2.status_code == 201
    assert response2.json()["name"] == "document-a.pdf"


def test_add_file_unique_name_suffix_non_file(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../files adds suffix when filename clashes with existing note."""

    papis_id, _ = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/notes",
        files={"file_upload": ("notes.tex", BytesIO(b"Note content"), "text/plain")},
    )

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("notes.tex", BytesIO(b"File content"), "text/plain")},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "notes-a.tex"


def test_add_file_file_name_wins_over_config(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../files file_name form field takes priority over add-file-name config."""
    import papis.config

    papis.config.set("add-file-name", "config-name")

    papis_id, _ = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        data={"filename": "explicit-name", "filename_formatter": "python"},
        files={"file_upload": ("test.pdf", BytesIO(b"content"), "application/pdf")},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "explicit-name.pdf"


def test_add_file_file_name_with_extension(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../files file_name with extension doesn't get duplicated."""

    papis_id, _ = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        data={"filename": "explicit-name.pdf", "filename_formatter": "python"},
        files={"file_upload": ("test.pdf", BytesIO(b"content"), "application/pdf")},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "explicit-name.pdf"


def test_add_file_format_pattern_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../files resolves a filename pattern with its formatter."""
    papis_id, path = create_test_document(client, title="Formatter File")

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        data={
            "filename": "{{ doc.title | lower | replace(' ', '-') }}",
            "filename_formatter": "jinja2",
        },
        files={"file_upload": ("ignored.pdf", BytesIO(b"content"), "application/pdf")},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "formatter-file.pdf"
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "formatter-file.pdf"))


def test_add_file_with_pattern_missing_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../files rejects a filename pattern without a formatter."""
    papis_id, _ = create_test_document(client, title="Missing Formatter")

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        data={"filename": "{{ doc.title | lower | replace(' ', '-') }}"},
        files={"file_upload": ("ignored.pdf", BytesIO(b"content"), "application/pdf")},
    )

    assert response.status_code == 400
    data = response.json()
    assert data["type"] == "/errors/missing-field"
    assert data["context"] == {"fields": ["filename_formatter"]}


def test_add_file_unknown_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """POST .../files rejects an unknown formatter."""
    papis_id, _ = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        data={"filename": "new.pdf", "filename_formatter": "not-a-formatter"},
        files={"file_upload": ("file.pdf", BytesIO(b"content"), "application/pdf")},
    )

    assert response.status_code == 400
    assert response.json()["type"] == "/errors/unknown-formatter"


def test_add_file_respects_config(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../files uses add-file-name config when no file_name given."""
    import papis.config

    papis.config.set("add-file-name", "from-config")

    papis_id, _ = create_test_document(client)

    response = client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={
            "file_upload": ("ignored-name.pdf", BytesIO(b"content"), "application/pdf")
        },
    )

    assert response.status_code == 201
    assert response.json()["name"] == "from-config.pdf"


def test_document_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../files returns 404 for non-existent document."""

    response = client.get("/api/v1/libraries/test/documents/nonexistent-id/files")
    assert response.status_code == 404

    response = client.post(
        "/api/v1/libraries/test/documents/nonexistent-id/files",
        files={"file_upload": ("test.pdf", BytesIO(b"Content"), "application/pdf")},
    )
    assert response.status_code == 404


def test_add_file_via_symlink(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """POST .../files with link_file creates a symlink (local mode)."""
    import tempfile

    papis_id, doc_path = create_test_document(client)

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", delete=False, encoding="utf-8"
    ) as f:
        f.write("hello from symlink")
        src_path = f.name

    try:
        response = client.post(
            f"/api/v1/libraries/test/documents/{papis_id}/files",
            data={"link_file": src_path},
        )

        assert response.status_code == 201
        filename = response.json()["name"]

        list_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")
        assert filename in [f["name"] for f in list_response.json()["files"]]

        file_on_disk = os.path.join(tmp_config.libdir, doc_path, filename)
        assert os.path.islink(file_on_disk)
        assert os.path.samefile(os.readlink(file_on_disk), src_path)

        download = client.get(
            f"/api/v1/libraries/test/documents/{papis_id}/files/{filename}"
        )
        assert download.status_code == 200
        assert download.content == b"hello from symlink"
    finally:
        os.unlink(src_path)


# =============================================================================
# GET /libraries/{library}/documents/{id}/files/{file}
# =============================================================================


def test_download_file(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """GET .../files/{file} downloads a file."""

    papis_id, _ = create_test_document(client)

    file_content = b"Download test content"
    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={
            "file_upload": ("download.pdf", BytesIO(file_content), "application/pdf")
        },
    )

    response = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/files/download.pdf"
    )

    assert response.status_code == 200
    assert response.content == file_content


def test_download_file_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../files/{file} returns 404 for non-existent file."""

    papis_id, _ = create_test_document(client)

    response = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/files/nonexistent.pdf"
    )

    assert response.status_code == 404


def test_download_file_with_special_chars(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../files/{file} can download a file with special characters in name."""
    from papis.document import Document
    from papis.server.routes.libraries import get_db

    papis_id, doc_path = create_test_document(
        client, path="special-chars-test", title="Special Chars File Test"
    )

    special_filename = "test%file.pdf"
    with open(
        os.path.join(tmp_config.libdir, doc_path, special_filename),
        "w",
        encoding="utf-8",
    ) as f:
        f.write("content")
    doc = Document(folder=os.path.join(tmp_config.libdir, doc_path))
    doc["files"] = [special_filename]
    doc.save()
    get_db("test").update(doc)

    response = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/files/{special_filename}"
    )
    assert response.status_code == 200
    assert response.content == b"content"


def test_download_rejects_path_outside_document(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../files/{file} cannot escape the document folder."""
    from papis.document import Document
    from papis.server.routes.libraries import get_db

    papis_id, doc_path = create_test_document(
        client, path="traversal-test", title="Traversal Test"
    )

    outside = os.path.join(tmp_config.libdir, "outside.pdf")
    with open(outside, "wb") as f:
        f.write(b"secret")

    doc = Document(folder=os.path.join(tmp_config.libdir, doc_path))
    doc["files"] = ["../outside.pdf"]
    doc.save()
    get_db("test").update(doc)

    response = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/files/..%2Foutside.pdf"
    )
    assert response.status_code == 404


# =============================================================================
# PUT /libraries/{library}/documents/{id}/files/{file}
# =============================================================================


def test_replace_file(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """PUT .../files/{file} replaces file content."""

    papis_id, _ = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={
            "file_upload": (
                "original.pdf",
                BytesIO(b"Original content"),
                "application/pdf",
            )
        },
    )

    new_content = b"Replaced content"
    response = client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/files/original.pdf",
        files={
            "file_upload": ("original.pdf", BytesIO(new_content), "application/pdf")
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "original.pdf"

    download = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/files/original.pdf"
    )
    assert download.content == new_content


@pytest.mark.skipif(
    sys.platform == "win32", reason="Windows has no POSIX permission bits"
)
def test_replace_file_mode(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PUT .../files/{file} keeps the mode of the file it replaces."""

    papis_id, doc_path = create_test_document(client)

    probe_path = os.path.join(tmp_config.tmpdir, "probe.txt")
    with open(probe_path, "w", encoding="utf-8"):
        pass
    expected_mode = stat.S_IMODE(os.stat(probe_path).st_mode)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("paper.pdf", BytesIO(b"content"), "application/pdf")},
    )

    file_path = os.path.join(tmp_config.libdir, doc_path, "paper.pdf")
    assert stat.S_IMODE(os.stat(file_path).st_mode) == expected_mode

    os.chmod(file_path, 0o600)
    response = client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/files/paper.pdf",
        files={"file_upload": ("paper.pdf", BytesIO(b"other"), "application/pdf")},
    )

    assert response.status_code == 200
    assert stat.S_IMODE(os.stat(file_path).st_mode) == 0o600


def test_replace_file_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PUT .../files/{file} returns 404 for non-existent file."""

    papis_id, _ = create_test_document(client)

    response = client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/files/nonexistent.pdf",
        files={
            "file_upload": ("nonexistent.pdf", BytesIO(b"Content"), "application/pdf")
        },
    )

    assert response.status_code == 404


def test_replace_file_with_special_chars(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PUT .../files/{file} can replace a file with special characters in name."""
    from papis.document import Document
    from papis.server.routes.libraries import get_db

    papis_id, doc_path = create_test_document(
        client, path="special-chars-test", title="Special Chars File Test"
    )

    special_filename = "test%file.pdf"
    with open(
        os.path.join(tmp_config.libdir, doc_path, special_filename),
        "w",
        encoding="utf-8",
    ) as f:
        f.write("content")

    doc = Document(folder=os.path.join(tmp_config.libdir, doc_path))
    doc["files"] = [special_filename]
    doc.save()
    get_db("test").update(doc)

    response = client.put(
        f"/api/v1/libraries/test/documents/{papis_id}/files/{special_filename}",
        files={
            "file_upload": (
                special_filename,
                BytesIO(b"new content"),
                "application/pdf",
            )
        },
    )
    assert response.status_code == 200
    assert response.json()["name"] == special_filename


def test_replace_linked_file_rejected(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PUT .../files/{file} cannot replace a linked file's target."""
    import tempfile

    papis_id, doc_path = create_test_document(
        client, path="linked-replace-test", title="Linked Replace Test"
    )

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", delete=False, encoding="utf-8"
    ) as f:
        f.write("original target content")
        src_path = f.name

    try:
        created = client.post(
            f"/api/v1/libraries/test/documents/{papis_id}/files",
            data={"link_file": src_path},
        )
        assert created.status_code == 201
        filename = created.json()["name"]

        response = client.put(
            f"/api/v1/libraries/test/documents/{papis_id}/files/{filename}",
            files={"file_upload": (filename, BytesIO(b"new content"), "text/plain")},
        )

        assert response.status_code == 400
        assert response.json()["type"] == "/errors/linked-file"

        file_on_disk = os.path.join(tmp_config.libdir, doc_path, filename)
        assert os.path.islink(file_on_disk)
        with open(src_path, encoding="utf-8") as f:
            assert f.read() == "original target content"
    finally:
        os.unlink(src_path)


# =============================================================================
# DELETE /libraries/{library}/documents/{id}/files/{file}
# =============================================================================


def test_delete_file(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """DELETE .../files/{file} removes a file from document."""

    papis_id, path = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={
            "file_upload": ("todelete.pdf", BytesIO(b"To delete"), "application/pdf")
        },
    )

    response = client.delete(
        f"/api/v1/libraries/test/documents/{papis_id}/files/todelete.pdf"
    )

    assert response.status_code == 204

    list_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")
    assert "todelete.pdf" not in [f["name"] for f in list_response.json()["files"]]

    # Verify on disk
    file_path = os.path.join(tmp_config.libdir, path, "todelete.pdf")
    assert not os.path.exists(file_path), "File should be deleted from disk"


def test_delete_file_missing_on_disk(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """DELETE .../files/{file} cleans up metadata even when file is gone."""

    papis_id, doc_path = create_test_document(
        client, path="delete-stale-file", title="Delete Stale File"
    )

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("gone.pdf", BytesIO(b"content"), "application/pdf")},
    )
    os.unlink(os.path.join(tmp_config.libdir, doc_path, "gone.pdf"))

    response = client.delete(
        f"/api/v1/libraries/test/documents/{papis_id}/files/gone.pdf"
    )
    assert response.status_code == 204

    list_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")
    assert "gone.pdf" not in [f["name"] for f in list_response.json()["files"]]


def test_delete_file_rejects_path_outside_document(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """DELETE .../files/{file} cannot delete files outside the document folder."""
    from papis.document import Document
    from papis.server.routes.libraries import get_db

    papis_id, doc_path = create_test_document(
        client, path="delete-traversal-test", title="Delete Traversal Test"
    )

    outside = os.path.join(tmp_config.libdir, "outside.pdf")
    with open(outside, "wb") as f:
        f.write(b"secret")

    doc = Document(folder=os.path.join(tmp_config.libdir, doc_path))
    doc["files"] = ["../outside.pdf"]
    doc.save()
    get_db("test").update(doc)

    response = client.delete(
        f"/api/v1/libraries/test/documents/{papis_id}/files/..%2Foutside.pdf"
    )

    assert response.status_code == 404
    assert os.path.exists(outside), "File outside the document must not be deleted"


def test_delete_file_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """DELETE .../files/{file} returns 404 for non-existent file."""

    papis_id, _ = create_test_document(client)

    response = client.delete(
        f"/api/v1/libraries/test/documents/{papis_id}/files/nonexistent.pdf"
    )

    assert response.status_code == 404


def test_delete_file_with_special_chars(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """DELETE .../files/{file} can delete a file with special characters in name."""
    from papis.document import Document
    from papis.server.routes.libraries import get_db

    papis_id, doc_path = create_test_document(
        client, path="special-chars-test", title="Special Chars File Test"
    )

    special_filename = "test%file.pdf"
    with open(
        os.path.join(tmp_config.libdir, doc_path, special_filename),
        "w",
        encoding="utf-8",
    ) as f:
        f.write("content")

    doc = Document(folder=os.path.join(tmp_config.libdir, doc_path))
    doc["files"] = [special_filename]
    doc.save()
    get_db("test").update(doc)

    response = client.delete(
        f"/api/v1/libraries/test/documents/{papis_id}/files/{special_filename}"
    )
    assert response.status_code == 204
    assert client.get(f"/api/v1/libraries/test/documents/{papis_id}/files").json() == {
        "files": []
    }


# =============================================================================
# PATCH /libraries/{library}/documents/{id}/files
# =============================================================================


def test_rename_file(client: TestClient, tmp_config: TemporaryConfiguration) -> None:
    """PATCH .../files renames a file."""

    papis_id, path = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("oldname.pdf", BytesIO(b"Content"), "application/pdf")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/oldname.pdf",
        json={"filename": "newname.pdf", "filename_formatter": "python"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "newname.pdf"

    list_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")
    files = list_response.json()["files"]
    assert "newname.pdf" in [f["name"] for f in files]
    assert "oldname.pdf" not in [f["name"] for f in files]

    # Verify on disk
    old_file = os.path.join(tmp_config.libdir, path, "oldname.pdf")
    new_file = os.path.join(tmp_config.libdir, path, "newname.pdf")
    assert os.path.exists(new_file)
    assert not os.path.exists(old_file)


def test_rename_file_format_pattern_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """PATCH .../files resolves a filename pattern with its formatter."""
    papis_id, path = create_test_document(client, title="Formatter File")
    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("old.pdf", BytesIO(b"content"), "application/pdf")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/old.pdf",
        json={
            "filename": "{{ doc.title | lower | replace(' ', '-') }}",
            "filename_formatter": "jinja2",
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "formatter-file.pdf"
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "formatter-file.pdf"))
    assert not os.path.exists(os.path.join(tmp_config.libdir, path, "old.pdf"))


def test_rename_file_with_pattern_missing_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """PATCH .../files rejects a filename pattern without a formatter."""
    papis_id, path = create_test_document(client, title="Missing Formatter")
    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("old.pdf", BytesIO(b"content"), "application/pdf")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/old.pdf",
        json={"filename": "{{ doc.title | lower | replace(' ', '-') }}"},
    )

    assert response.status_code == 400
    data = response.json()
    assert data["type"] == "/errors/missing-field"
    assert data["context"] == {"fields": ["filename_formatter"]}
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "old.pdf"))


def test_rename_file_unknown_formatter(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """PATCH .../files rejects an unknown formatter."""
    papis_id, path = create_test_document(client)
    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("old.pdf", BytesIO(b"content"), "application/pdf")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/old.pdf",
        json={"filename": "new.pdf", "filename_formatter": "not-a-formatter"},
    )

    assert response.status_code == 400
    assert response.json()["type"] == "/errors/unknown-formatter"
    assert os.path.exists(os.path.join(tmp_config.libdir, path, "old.pdf"))
    assert not os.path.exists(os.path.join(tmp_config.libdir, path, "new.pdf"))


def test_rename_file_preserves_extension(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../files preserves the original file extension when body has none."""

    papis_id, _ = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("paper.pdf", BytesIO(b"Content"), "application/pdf")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/paper.pdf",
        json={"filename": "newname", "filename_formatter": "python"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "newname.pdf"


def test_rename_file_not_found(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../files returns 404 when old file not in document."""

    papis_id, _ = create_test_document(client)

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/nonexistent.pdf",
        json={"filename": "new.pdf", "filename_formatter": "python"},
    )

    assert response.status_code == 404


def test_rename_file_path_normalization(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../files normalizes special characters in new filename."""

    papis_id, path = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("oldname.pdf", BytesIO(b"Content"), "application/pdf")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/oldname.pdf",
        json={
            "filename": "new!!name<>with/special*chars.pdf",
            "filename_formatter": "python",
        },
    )
    assert response.status_code == 200

    list_response = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files")
    files = list_response.json()["files"]
    assert files == [{"name": "new-name-with-special-chars.pdf"}]

    # Verify on disk
    old_file = os.path.join(tmp_config.libdir, path, "oldname.pdf")
    new_file = os.path.join(tmp_config.libdir, path, "new-name-with-special-chars.pdf")
    assert os.path.exists(new_file), "New file should exist on disk"
    assert not os.path.exists(old_file), "Old file should be renamed (deleted)"


def test_rename_file_self_rename(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../files returns the same name when renaming to itself."""

    papis_id, path = create_test_document(client)

    content = b"Original content"
    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("doc.pdf", BytesIO(content), "application/pdf")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/doc.pdf",
        json={"filename": "doc.pdf", "filename_formatter": "python"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "doc.pdf"

    # Verify file still exists with original content
    file_path = os.path.join(tmp_config.libdir, path, "doc.pdf")
    assert os.path.exists(file_path)
    with open(file_path, "rb") as f:
        assert f.read() == content


def test_rename_file_conflict(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../files returns 409 when the target filename already exists."""

    papis_id, path = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("file1.pdf", BytesIO(b"Content 1"), "application/pdf")},
    )
    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("file2.pdf", BytesIO(b"Content 2"), "application/pdf")},
    )

    response = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/file1.pdf",
        json={"filename": "file2.pdf", "filename_formatter": "python"},
    )
    assert response.status_code == 409
    data = response.json()
    assert data["type"] == "/errors/file-exists"
    assert data["context"] == {"id": papis_id, "file": "file2.pdf"}

    # Nothing renamed, nothing suffixed
    files = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files").json()[
        "files"
    ]
    assert [f["name"] for f in files] == ["file1.pdf", "file2.pdf"]

    doc_dir = os.path.join(tmp_config.libdir, path)
    assert os.path.exists(os.path.join(doc_dir, "file1.pdf"))
    assert os.path.exists(os.path.join(doc_dir, "file2.pdf"))
    assert not os.path.exists(os.path.join(doc_dir, "file2-a.pdf"))


def test_rename_file_derived_name_suffixes(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """PATCH .../files without a filename derives the name and avoids clashes."""

    import papis.config

    papis_id, path = create_test_document(client, title="Paper")

    for name in ("a.pdf", "b.pdf"):
        client.post(
            f"/api/v1/libraries/test/documents/{papis_id}/files",
            files={"file_upload": (name, BytesIO(name.encode()), "application/pdf")},
        )

    papis.config.set("add-file-name", "{doc[title]}")

    first = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/a.pdf", json={}
    )
    assert first.status_code == 200
    assert first.json()["name"] == "paper.pdf"

    second = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/b.pdf", json={}
    )
    assert second.status_code == 200
    assert second.json()["name"] == "paper-a.pdf"

    # ... but naming that same target explicitly is a conflict
    conflict = client.patch(
        f"/api/v1/libraries/test/documents/{papis_id}/files/paper.pdf",
        json={"filename": "paper-a.pdf", "filename_formatter": "python"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["type"] == "/errors/file-exists"
    doc_dir = os.path.join(tmp_config.libdir, path)
    assert sorted(f for f in os.listdir(doc_dir) if f != "info.yaml") == [
        "paper-a.pdf",
        "paper.pdf",
    ]


# =============================================================================
# ETag headers on mutation endpoints
# =============================================================================


def test_download_file_etag(
    client: TestClient, tmp_config: TemporaryConfiguration
) -> None:
    """GET .../files/{file} returns an ETag header based on file mtime."""

    papis_id, _ = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("dl-etag.pdf", BytesIO(b"Content"), "application/pdf")},
    )

    response = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/files/dl-etag.pdf"
    )
    assert response.status_code == 200
    assert "etag" in response.headers
    etag = response.headers["etag"]
    assert etag.startswith('"')
    assert etag.endswith('"')


def test_download_file_if_none_match_304(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """If-None-Match matching ETag returns 304."""

    papis_id, _ = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("cache.pdf", BytesIO(b"Content"), "application/pdf")},
    )

    # First download to get ETag
    r1 = client.get(f"/api/v1/libraries/test/documents/{papis_id}/files/cache.pdf")
    assert r1.status_code == 200
    etag = r1.headers["etag"]

    # Second download with If-None-Match
    r2 = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/files/cache.pdf",
        headers={"If-None-Match": etag},
    )
    assert r2.status_code == 304


def test_download_file_if_none_match_mismatch(
    client: TestClient,
    tmp_config: TemporaryConfiguration,
) -> None:
    """If-None-Match non-matching ETag returns 200 with body."""

    papis_id, _ = create_test_document(client)

    client.post(
        f"/api/v1/libraries/test/documents/{papis_id}/files",
        files={"file_upload": ("mismatch.pdf", BytesIO(b"Content"), "application/pdf")},
    )

    response = client.get(
        f"/api/v1/libraries/test/documents/{papis_id}/files/mismatch.pdf",
        headers={"If-None-Match": '"0"'},
    )
    assert response.status_code == 200
    assert "etag" in response.headers
