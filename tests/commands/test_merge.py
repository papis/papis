from __future__ import annotations

import logging
import os
import shutil
from typing import TYPE_CHECKING, Any

import pytest

import papis.database
from papis.testing import PapisRunner, TemporaryLibrary

if TYPE_CHECKING:
    from _pytest.monkeypatch import MonkeyPatch

    from papis.document import Document


def put_file(doc: Document, name: str, content: str) -> str:
    """Write a file into *doc*'s folder and register it in its metadata."""
    from papis.api import save_doc

    folder = doc.get_main_folder()
    assert folder is not None
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as fd:
        fd.write(content)
    doc["files"] = [*doc.get("files", []), name]
    save_doc(doc)
    return path


def put_note(doc: Document, name: str, content: str) -> str:
    """Write a note into *doc*'s folder and register it as its ``notes``."""
    from papis.api import save_doc

    path = put_file(doc, name, content)
    doc["files"].remove(name)
    doc["notes"] = name
    save_doc(doc)
    return path


@pytest.fixture
def no_prompts(monkeypatch: MonkeyPatch) -> None:
    """Fail if the command prompts in batch mode."""
    import papis.pick
    import papis.tui.utils
    import papis.utils

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("batch mode must not prompt")

    monkeypatch.setattr(papis.pick, "pick_doc", fail)
    monkeypatch.setattr(papis.utils, "update_doc_from_data_interactively", fail)
    monkeypatch.setattr(papis.tui.utils, "select_range", fail)
    monkeypatch.setattr(papis.tui.utils, "confirm", fail)


def test_run_merges_files_and_metadata(tmp_library: TemporaryLibrary) -> None:
    """Selected files are copied into the main document and metadata is merged."""
    from papis.commands.merge import run
    from papis.document import Document

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    put_file(a, "a.pdf", "a")
    put_file(b, "b.pdf", "b")

    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None

    changeset = Document(data={"title": "Merged"})
    changeset.set_folder(b_folder)
    changeset["files"] = ["b.pdf"]

    run(a, changeset)

    assert a["title"] == "Merged"
    assert a["files"] == ["a.pdf", "b.pdf"]
    assert os.path.exists(os.path.join(a_folder, "a.pdf"))
    with open(os.path.join(a_folder, "b.pdf"), encoding="utf-8") as fd:
        assert fd.read() == "b"
    assert os.path.exists(b_folder)


def test_run_normalizes_names(tmp_library: TemporaryLibrary) -> None:
    """Copied file names are normalized before being made unique."""
    from papis.commands.merge import run
    from papis.document import Document

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    put_file(a, "my-paper.pdf", "keep")
    put_file(b, "My Paper.pdf", "b")

    b_folder = b.get_main_folder()
    assert b_folder is not None
    changeset = Document()
    changeset.set_folder(b_folder)
    changeset["files"] = ["My Paper.pdf"]

    run(a, changeset)

    assert a["files"] == ["my-paper.pdf", "my-paper-a.pdf"]
    a_folder = a.get_main_folder()
    assert a_folder is not None
    with open(os.path.join(a_folder, "my-paper.pdf"), encoding="utf-8") as fd:
        assert fd.read() == "keep"
    with open(os.path.join(a_folder, "my-paper-a.pdf"), encoding="utf-8") as fd:
        assert fd.read() == "b"


@pytest.mark.parametrize("a_note", [None, "notes.md", "a-notes.md"])
def test_run_notes(tmp_library: TemporaryLibrary, a_note: str | None) -> None:
    """Notes are copied and replace the old one."""
    from papis.commands.merge import run
    from papis.document import Document

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    if a_note is not None:
        put_note(a, a_note, "a note")
    put_note(b, "notes.md", "b note")

    b_folder = b.get_main_folder()
    assert b_folder is not None
    changeset = Document()
    changeset.set_folder(b_folder)
    changeset["notes"] = "notes.md"

    run(a, changeset)

    a_folder = a.get_main_folder()
    assert a_folder is not None
    assert a["notes"] == "notes.md"
    assert set(os.listdir(a_folder)) == {"info.yaml", "notes.md"}
    with open(os.path.join(a_folder, "notes.md"), encoding="utf-8") as fd:
        assert fd.read() == "b note"


@pytest.mark.parametrize("target", ["copy", "replace"])
def test_run_notes_failure(
    tmp_library: TemporaryLibrary, monkeypatch: MonkeyPatch, target: str
) -> None:
    """A failed note copy leaves the old note and no temporary files behind."""
    from papis.commands.merge import run
    from papis.document import Document

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    put_note(a, "notes.md", "a note")
    put_note(b, "notes.md", "b note")

    b_folder = b.get_main_folder()
    assert b_folder is not None
    changeset = Document()
    changeset.set_folder(b_folder)
    changeset["notes"] = "notes.md"

    def fail(*args: Any, **kwargs: Any) -> None:
        raise OSError("no space left")

    monkeypatch.setattr(shutil if target == "copy" else os, target, fail)
    with pytest.raises(OSError):
        run(a, changeset)

    a_folder = a.get_main_folder()
    assert a_folder is not None
    assert a["notes"] == "notes.md"
    assert set(os.listdir(a_folder)) == {"info.yaml", "notes.md"}
    with open(os.path.join(a_folder, "notes.md"), encoding="utf-8") as fd:
        assert fd.read() == "a note"


@pytest.mark.skipif(
    not shutil.which("git"), reason="Test requires 'git' executable to be in the PATH"
)
@pytest.mark.library_setup(use_git=True)
def test_run_git(tmp_library: TemporaryLibrary) -> None:
    """The merge is committed with a merge-specific message."""
    import subprocess

    from papis.commands.merge import run
    from papis.document import Document

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    put_file(b, "paper.pdf", "b")
    put_note(b, "notes.md", "b note")
    put_note(a, "a-notes.md", "a note")

    # NOTE: commit the setup, so that replacing the note is a tracked deletion
    subprocess.run(["git", "add", "--all"], cwd=tmp_library.libdir, check=True)
    subprocess.run(["git", "commit", "-m", "setup"], cwd=tmp_library.libdir, check=True)

    b_folder = b.get_main_folder()
    assert b_folder is not None
    changeset = Document()
    changeset.set_folder(b_folder)
    changeset["files"] = ["paper.pdf"]
    changeset["notes"] = "notes.md"

    run(a, changeset, git=True)

    result = subprocess.run(
        ["git", "show", "--format=%s", "--name-status", "HEAD"],
        cwd=tmp_library.libdir,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Merge information into" in result.stdout
    for name in ["paper.pdf", "notes.md", "a-notes.md"]:
        assert name in result.stdout


def test_cli(
    tmp_library: TemporaryLibrary,
    monkeypatch: MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Picked metadata and files are carried over and B is removed."""
    import papis.pick
    import papis.tui.utils
    import papis.utils
    from papis.commands.merge import cli
    from papis.document import from_folder

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    put_file(a, "a-paper.pdf", "a")
    put_file(b, "paper.pdf", "b")
    b_dropped = put_file(b, "other.pdf", "o")

    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None
    id_a = a["papis_id"]
    title_b = b["title"]

    def fake_update_doc_from_data_interactively(
        data: dict[str, Any], other: dict[str, Any], name: str
    ) -> None:
        data["title"] = other["title"]

    def fake_select_range(options: list[str], message: str, **kwargs: Any) -> list[int]:
        return [next(i for i, o in enumerate(options) if o.endswith("paper.pdf"))]

    monkeypatch.setattr(papis.pick, "pick_doc", lambda docs, **kw: [a, b])
    monkeypatch.setattr(
        papis.utils,
        "update_doc_from_data_interactively",
        fake_update_doc_from_data_interactively,
    )
    monkeypatch.setattr(papis.tui.utils, "select_range", fake_select_range)
    monkeypatch.setattr(papis.tui.utils, "confirm", lambda *args, **kw: True)

    caplog.set_level(logging.INFO)
    result = PapisRunner().invoke(cli, ["author:popper OR author:krishnamurti"])
    assert result.exit_code == 0

    assert "will be removed" in caplog.text

    assert not os.path.exists(b_folder)
    assert not os.path.exists(b_dropped)

    merged = from_folder(a_folder)
    assert merged["papis_id"] == id_a
    assert merged["title"] == title_b
    assert merged["files"] == ["a-paper.pdf", "paper.pdf"]
    with open(os.path.join(a_folder, "paper.pdf"), encoding="utf-8") as fd:
        assert fd.read() == "b"


def test_cli_second(tmp_library: TemporaryLibrary, no_prompts: None) -> None:
    """``--second`` reverses the merge direction."""
    from papis.commands.merge import cli

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})
    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None

    # sorting by title puts b first; --second reverses this, so a is the main
    # document and b is removed
    result = PapisRunner().invoke(
        cli,
        [
            "--batch",
            "--second",
            "--sort",
            "title",
            "author:popper OR author:krishnamurti",
        ],
    )
    assert result.exit_code == 0

    assert os.path.exists(a_folder)
    assert not os.path.exists(b_folder)


@pytest.mark.parametrize("a_has_notes", [False, True])
def test_cli_notes(
    tmp_library: TemporaryLibrary,
    monkeypatch: MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    a_has_notes: bool,
) -> None:
    """The notes of B replace the notes of A."""
    import papis.pick
    import papis.tui.utils
    import papis.utils
    from papis.commands.merge import cli
    from papis.document import from_folder

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    if a_has_notes:
        put_note(a, "notes.md", "a note")
    b_note = put_note(b, "notes.md", "b note")

    options_seen: list[str] = []

    def fake_select_range(options: list[str], message: str, **kwargs: Any) -> list[int]:
        options_seen.extend(options)
        return []

    monkeypatch.setattr(papis.pick, "pick_doc", lambda docs, **kw: [a, b])
    monkeypatch.setattr(
        papis.utils, "update_doc_from_data_interactively", lambda *args: None
    )
    monkeypatch.setattr(papis.tui.utils, "select_range", fake_select_range)
    monkeypatch.setattr(papis.tui.utils, "confirm", lambda *args, **kw: True)

    caplog.set_level(logging.INFO)
    result = PapisRunner().invoke(cli, ["author:popper OR author:krishnamurti"])
    assert result.exit_code == 0

    assert b_note not in options_seen

    if a_has_notes:
        assert "will be replaced" in caplog.text

    a_folder = a.get_main_folder()
    assert a_folder is not None
    merged = from_folder(a_folder)
    assert merged["notes"] == "notes.md"
    with open(os.path.join(a_folder, "notes.md"), encoding="utf-8") as fd:
        assert fd.read() == "b note"


def test_cli_declined_notes(
    tmp_library: TemporaryLibrary,
    monkeypatch: MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Declining B's notes warns that they are removed with B."""
    import papis.pick
    import papis.tui.utils
    import papis.utils
    from papis.commands.merge import cli
    from papis.document import from_folder

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    put_note(b, "notes.md", "b note")
    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None

    monkeypatch.setattr(papis.pick, "pick_doc", lambda docs, **kw: [a, b])
    monkeypatch.setattr(
        papis.utils, "update_doc_from_data_interactively", lambda *args: None
    )
    monkeypatch.setattr(
        papis.tui.utils,
        "select_range",
        lambda options, *args, **kw: list(range(len(options))),
    )
    monkeypatch.setattr(
        papis.tui.utils, "confirm", lambda message, **kw: "notes" not in message
    )

    caplog.set_level(logging.INFO)
    result = PapisRunner().invoke(cli, ["author:popper OR author:krishnamurti"])
    assert result.exit_code == 0

    assert "will be removed" in caplog.text
    assert not os.path.exists(b_folder)
    assert "notes" not in from_folder(a_folder)


def test_cli_cancel(tmp_library: TemporaryLibrary, monkeypatch: MonkeyPatch) -> None:
    """Declining the final confirmation leaves both documents untouched."""
    import papis.pick
    import papis.tui.utils
    import papis.utils
    from papis.commands.merge import cli
    from papis.document import from_folder

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None

    a_title = a["title"]
    b_title = b["title"]
    a_entries = set(os.listdir(a_folder))
    b_entries = set(os.listdir(b_folder))

    monkeypatch.setattr(papis.pick, "pick_doc", lambda docs, **kw: [a, b])
    monkeypatch.setattr(
        papis.utils, "update_doc_from_data_interactively", lambda *args: None
    )
    monkeypatch.setattr(papis.tui.utils, "select_range", lambda *args, **kw: [])
    monkeypatch.setattr(papis.tui.utils, "confirm", lambda *args, **kw: False)

    result = PapisRunner().invoke(cli, ["author:popper OR author:krishnamurti"])
    assert result.exit_code == 0

    assert set(os.listdir(a_folder)) == a_entries
    assert set(os.listdir(b_folder)) == b_entries
    assert from_folder(a_folder)["title"] == a_title
    assert from_folder(b_folder)["title"] == b_title


def test_cli_batch(
    tmp_library: TemporaryLibrary,
    no_prompts: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Batch mode fills in missing metadata, keeps conflicting values, and
    carries over all files plus B's notes (if A has none)."""
    from papis.commands.merge import cli
    from papis.document import from_folder
    from papis.paths import normalize_path_part

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    b["abstract"] = "b abstract"
    put_file(b, "paper.pdf", "b")
    put_note(b, "notes.md", "b note")

    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None

    id_a = a["papis_id"]
    title_a = a["title"]
    a_names = list(a.get("files", []))
    b_names = [normalize_path_part(name) for name in b["files"]]

    caplog.set_level(logging.INFO)
    result = PapisRunner().invoke(
        cli,
        [
            "--batch",
            "--sort",
            "title",
            "--reverse",
            "author:popper OR author:krishnamurti",
        ],
    )
    assert result.exit_code == 0

    assert "Keeping the values of A" in caplog.text
    assert "title" in caplog.text

    merged = from_folder(a_folder)
    assert merged["title"] == title_a
    assert merged["abstract"] == "b abstract"
    assert merged["papis_id"] == id_a
    assert sorted(merged["files"]) == sorted([*a_names, *b_names])
    assert merged["notes"] == "notes.md"
    with open(os.path.join(a_folder, "notes.md"), encoding="utf-8") as fd:
        assert fd.read() == "b note"

    assert not os.path.exists(b_folder)


def test_cli_batch_keeps_a_notes(
    tmp_library: TemporaryLibrary,
    no_prompts: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Batch mode keeps A's notes (if they exist) instead of replacing them with B's."""
    from papis.commands.merge import cli
    from papis.document import from_folder

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    put_note(a, "a-notes.md", "a note")
    put_note(b, "notes.md", "b note")

    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None

    caplog.set_level(logging.INFO)
    result = PapisRunner().invoke(
        cli,
        [
            "--batch",
            "--sort",
            "title",
            "--reverse",
            "author:popper OR author:krishnamurti",
        ],
    )
    assert result.exit_code == 0

    assert "will be removed" in caplog.text

    merged = from_folder(a_folder)
    assert merged["notes"] == "a-notes.md"
    with open(os.path.join(a_folder, "a-notes.md"), encoding="utf-8") as fd:
        assert fd.read() == "a note"
    assert not os.path.exists(os.path.join(a_folder, "notes.md"))
    assert not os.path.exists(b_folder)


def test_cli_batch_needs_two(
    tmp_library: TemporaryLibrary,
    no_prompts: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Batch mode requires a query matching exactly two documents."""
    from papis.commands.merge import cli

    db = papis.database.get()
    (b,) = db.query_dict({"author": "krishnamurti"})
    b_folder = b.get_main_folder()
    assert b_folder is not None

    caplog.set_level(logging.INFO)
    result = PapisRunner().invoke(cli, ["--batch", "krishnamurti"])
    assert result.exit_code == 0
    assert "exactly two documents" in caplog.text
    assert os.path.exists(b_folder)

    caplog.clear()
    result = PapisRunner().invoke(cli, ["--batch", "no-such-author"])
    assert result.exit_code == 0
    assert "No documents retrieved" in caplog.text


def test_cli_keep_two(tmp_library: TemporaryLibrary, monkeypatch: MonkeyPatch) -> None:
    """``--keep`` leaves document B in place."""
    import papis.pick
    import papis.tui.utils
    import papis.utils
    from papis.commands.merge import cli
    from papis.document import from_folder

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})

    put_file(b, "paper.pdf", "b")
    b_dropped = put_file(b, "other.pdf", "o")
    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None
    a_names = list(a.get("files", []))

    def fake_select_range(options: list[str], message: str, **kwargs: Any) -> list[int]:
        return [next(i for i, o in enumerate(options) if o.endswith("paper.pdf"))]

    monkeypatch.setattr(papis.pick, "pick_doc", lambda docs, **kw: [a, b])
    monkeypatch.setattr(
        papis.utils, "update_doc_from_data_interactively", lambda *args: None
    )
    monkeypatch.setattr(papis.tui.utils, "select_range", fake_select_range)
    monkeypatch.setattr(papis.tui.utils, "confirm", lambda *args, **kw: True)

    result = PapisRunner().invoke(
        cli, ["--keep", "author:popper OR author:krishnamurti"]
    )
    assert result.exit_code == 0

    assert os.path.exists(b_folder)
    assert os.path.exists(b_dropped)
    assert from_folder(a_folder)["files"] == [*a_names, "paper.pdf"]


def test_cli_failure(
    tmp_library: TemporaryLibrary,
    no_prompts: None,
    monkeypatch: MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed merge is reported and leaves both documents in place."""
    from papis.commands import merge
    from papis.commands.merge import cli

    db = papis.database.get()
    (a,) = db.query_dict({"author": "popper"})
    (b,) = db.query_dict({"author": "krishnamurti"})
    a_folder = a.get_main_folder()
    b_folder = b.get_main_folder()
    assert a_folder is not None and b_folder is not None

    def fake_run(*args: Any, **kwargs: Any) -> None:
        raise OSError("no space left")

    monkeypatch.setattr(merge, "run", fake_run)

    caplog.set_level(logging.INFO)
    result = PapisRunner().invoke(
        cli,
        [
            "--batch",
            "--sort",
            "title",
            "--reverse",
            "author:popper OR author:krishnamurti",
        ],
    )
    assert result.exit_code == 1
    assert "Failed to merge documents" in caplog.text
    assert "no space left" in caplog.text
    assert os.path.exists(a_folder)
    assert os.path.exists(b_folder)
