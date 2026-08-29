from __future__ import annotations

import os
import shutil
import sys
from typing import TYPE_CHECKING, Any

import pytest

from papis.document import Document
from papis.testing import PapisRunner, TemporaryConfiguration, TemporaryLibrary

if TYPE_CHECKING:
    from collections.abc import Callable


def make_document(name: str, dir: str, nfiles: int = 0) -> Document:
    folder = os.path.join(dir, name)
    if not os.path.exists(folder):
        os.makedirs(folder)

    from papis.testing import create_random_file

    files = [os.path.basename(create_random_file(dir=folder)) for _ in range(nfiles)]
    data = {"author": "Plato", "title": "Republic", "year": 375, "files": files}

    from papis.id import ID_KEY_NAME, compute_an_id

    doc = Document(folder, data)
    doc[ID_KEY_NAME] = compute_an_id(doc)
    doc.save()

    return doc


@pytest.mark.skipif(
    not shutil.which("git"), reason="Test requires 'git' executable to be in the PATH"
)
@pytest.mark.library_setup(use_git=True)
def test_add_run(tmp_library: TemporaryLibrary, nfiles: int = 5) -> None:
    from papis.commands.add import run

    # add non-existent file
    with pytest.raises(OSError, match=r"exist.pdf"):
        run(["/path/does/not/exist.pdf"], data={"author": "Bohm", "title": "My effect"})

    # add no files
    run([], data={"author": "Evangelista", "title": "MRCI"})

    from papis.database import get_database

    db = get_database()
    (doc,) = db.query_dict({"author": "Evangelista"})
    assert len(doc.get_files()) == 0

    # add many files
    data = {
        "journal": "International Journal of Quantum Chemistry",
        "language": "en",
        "issue": "15",
        "title": "How many-body perturbation theory has changed QM",
        "url": "https://doi.wiley.com/10.1002/qua.22384",
        "volume": "109",
        "author": "Kutzelnigg, Werner",
        "type": "article",
        "doi": "10.1002/qua.22384",
        "year": "2009",
        "ref": "2FJT2E3A",
    }
    paths = [tmp_library.create_random_file() for _ in range(nfiles)]

    run(paths, data=data, git=True)

    (doc,) = db.query_dict({"author": "Kutzelnigg"})
    assert len(doc.get_files()) == nfiles


def test_add_auto_doctor_run(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.add import run

    data = {
        "journal": "International Journal of Quantum Chemistry",
        "language": "en",
        "issue": "15",
        "title": "How many-body perturbation theory has changed QM",
        "url": "https://doi.wiley.com/10.1002/qua.22384",
        "volume": "109",
        "author": "Kutzelnigg, Werner",
        "type": "article",
        "doi": "10.1002/qua.22384",
        "year": "2009",
        "ref": "#{2FJT2E3A}",
    }
    paths: list[str] = []

    import papis.config

    # add document with auto-doctor on
    papis.config.set("doctor-default-checks", ["keys-missing", "field-type", "refs"])
    run(paths, data=data, auto_doctor=True)

    # check that all the broken fields are fixed
    from papis.database import get_database

    db = get_database()
    (doc,) = db.query_dict({"author": "Kutzelnigg"})

    assert doc["author_list"] == [{"given": "Werner", "family": "Kutzelnigg"}]
    assert isinstance(doc["year"], int) and doc["year"] == 2009
    assert doc["ref"] == "2FJT2E3A"


def test_add_set_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    result = cli_runner.invoke(
        cli,
        [
            "--set",
            "author",
            "Bertrand Russell",
            "--set",
            "title",
            "Principia",
            "--batch",
        ],
    )
    assert result.exit_code == 0

    from papis.database import get_database

    db = get_database()
    (doc,) = db.query_dict({"author": "Bertrand Russell"})
    assert doc["title"] == "Principia"
    assert not doc.get_files()


@pytest.mark.xfail(sys.platform == "win32", reason="Developer mode not enabled")
def test_add_link_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    filename = tmp_library.create_random_file()
    result = cli_runner.invoke(
        cli,
        [
            "--set",
            "author",
            "Plato",
            "--set",
            "title",
            "Republic",
            "--batch",
            "--link",
            filename,
        ],
    )
    assert result.exit_code == 0

    from papis.database import get_database

    db = get_database()
    (doc,) = db.query_dict({"author": "Plato"})

    files = doc.get_files()
    assert len(files) == 1
    assert os.path.islink(files[0])


def test_add_folder_name_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    filename = tmp_library.create_random_file()
    _, ext = os.path.splitext(filename)
    result = cli_runner.invoke(
        cli,
        [
            "--set",
            "author",
            "Aristotle",
            "--set",
            "title",
            "The apology of Socrates",
            "--batch",
            "--folder-name",
            "test-the-apology",
            "--file-name",
            f"test-the-apology{ext}",
            filename,
        ],
    )
    assert result.exit_code == 0

    from papis.database import get_database

    db = get_database()
    (doc,) = db.query_dict({"author": "Aristotle"})

    folder = doc.get_main_folder()
    assert folder is not None
    assert os.path.basename(folder) == "test-the-apology"

    files = doc.get_files()
    assert len(files) == 1
    assert os.path.basename(files[0]) == f"test-the-apology{ext}"


def test_add_from_folder_cli(
    tmp_library: TemporaryLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    doc = make_document("test-add-from-folder", tmp_library.tmpdir, nfiles=1)
    folder = doc.get_main_folder()
    assert folder is not None

    import papis.tui.utils
    import papis.utils

    with monkeypatch.context() as m:
        m.setattr(
            papis.utils,
            "update_doc_from_data_interactively",
            lambda doc, d, name: doc.update(d),
        )
        m.setattr(papis.utils, "open_file", lambda x: None)
        m.setattr(papis.tui.utils, "confirm", lambda *args: True)

        result = cli_runner.invoke(cli, ["--from", "folder", folder])
        assert result.exit_code == 0

    from papis.database import get_database

    db = get_database()

    from papis.database.cache import PickleDatabase

    if not isinstance(db, PickleDatabase):
        return

    db.documents = None
    (doc,) = db.query_dict({"author": "Plato"})

    assert doc["title"] == "Republic"
    assert len(doc.get_files()) == 1


def test_add_bibtex_cli(
    tmp_library: TemporaryLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    bibtex_string = (
        "@article{10.1002/andp.19053221004,\n"
        "    author = {A. Einstein},\n"
        "    doi = {10.1002/andp.19053221004},\n"
        "    issue = {10},\n"
        "    journal = {Ann. Phys.},\n"
        "    pages = {891--921},\n"
        "    title = {Zur Elektrodynamik bewegter Körper},\n"
        "    type = {article},\n"
        "    volume = {322},\n"
        "    year = {1905}\n"
        "}"
    )

    bibfile = os.path.join(tmp_library.tmpdir, "test-add.bib")
    with open(bibfile, "w", encoding="utf-8") as f:
        f.write(bibtex_string)

    import papis.tui.utils
    import papis.utils

    with monkeypatch.context() as m:
        m.setattr(
            papis.utils,
            "update_doc_from_data_interactively",
            lambda doc, d, name: doc.update(d),
        )
        m.setattr(papis.utils, "open_file", lambda x: None)
        m.setattr(papis.tui.utils, "confirm", lambda *args: True)

        filename = tmp_library.create_random_file()
        result = cli_runner.invoke(cli, ["--from", "bibtex", bibfile, filename])
        assert result.exit_code == 0

    db = papis.database.get()
    (doc,) = db.query_dict({"author": "einstein", "title": "Elektrodynamik bewegter"})

    assert doc["doi"] == "10.1002/andp.19053221004"
    assert len(doc.get_files()) == 1


def test_add_yaml_cli(
    tmp_library: TemporaryLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    from papis.commands.add import cli
    from papis.yaml import data_to_yaml

    cli_runner = PapisRunner()

    yamlfile = os.path.join(tmp_library.tmpdir, "test-add.yaml")
    data_to_yaml(
        yamlfile,
        {
            "author": "Tolkien",
            "title": "The lord of the rings",
        },
    )

    import papis.tui.utils
    import papis.utils

    with monkeypatch.context() as m:
        m.setattr(
            papis.utils,
            "update_doc_from_data_interactively",
            lambda doc, d, name: doc.update(d),
        )
        m.setattr(papis.utils, "open_file", lambda x: None)
        m.setattr(papis.tui.utils, "confirm", lambda *args: True)

        filename = tmp_library.create_random_file()
        result = cli_runner.invoke(cli, ["--from", "yaml", yamlfile, filename])
        assert result.exit_code == 0

    db = papis.database.get()
    (doc,) = db.query_dict({"author": "Tolkien"})

    assert len(doc.get_files()) == 1


def test_add_lib_cli(
    tmp_library: TemporaryLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    doc = make_document("test-add-from-folder", tmp_library.tmpdir)
    folder = doc.get_main_folder()
    assert folder is not None

    import papis.tui.utils
    import papis.utils

    with monkeypatch.context() as m:
        m.setattr(
            papis.utils,
            "update_doc_from_data_interactively",
            lambda doc, d, name: doc.update(d),
        )
        m.setattr(papis.tui.utils, "text_area", lambda *args, **kwargs: None)
        m.setattr(papis.utils, "open_file", lambda x: None)
        m.setattr(papis.tui.utils, "confirm", lambda *args: True)

        result = cli_runner.invoke(
            cli, ["--from", "lib", folder, "--open", "--confirm"]
        )
        assert result.exit_code == 0


def test_add_set_invalid_format_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    import papis.config

    papis.config.set(
        "add-file-name", "{doc[author_list][0][family]} - {doc[year]} - {doc[title]}"
    )

    result = cli_runner.invoke(
        cli,
        [
            "--set",
            "author",
            "Bertrand Russell",
            "--set",
            "title",
            "Principia",
            "--batch",
        ],
    )
    assert result.exit_code == 0

    import papis.database

    db = papis.database.get()
    (doc,) = db.query_dict({"author": "Bertrand Russell"})
    assert doc["title"] == "Principia"
    assert not doc.get_files()


@pytest.mark.skipif(
    not shutil.which("false"),
    reason="Test requires 'false' executable to be in the PATH",
)
def test_add_edit_failure(
    tmp_library: TemporaryLibrary, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tempfile

    import papis.config
    from papis.commands.add import run

    papis.config.set("editor", "false")

    temp_dirs = []
    mkdtemp = tempfile.mkdtemp

    def record_mkdtemp(*args: Any, **kwargs: Any) -> str:
        path: str = mkdtemp(*args, **kwargs)
        temp_dirs.append(path)
        return path

    monkeypatch.setattr(tempfile, "mkdtemp", record_mkdtemp)

    from papis.testing import create_random_file

    filename = create_random_file(dir=tmp_library.tmpdir)

    run(
        [filename],
        data={"author": "Whitehead", "title": "Process and Reality"},
        edit=True,
    )

    import papis.database

    db = papis.database.get()
    assert not db.query_dict({"author": "Whitehead"})

    # the temporary document folder should not be left behind (see gh-1211)
    assert temp_dirs
    assert not [d for d in temp_dirs if os.path.exists(d)]


def test_add_nested_folder_name_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    filename = tmp_library.create_random_file()
    result = cli_runner.invoke(
        cli,
        [
            "--set",
            "author",
            "Euclid",
            "--set",
            "title",
            "Elements",
            "--batch",
            "--folder-name",
            "math/ancient/elements",
            filename,
        ],
    )
    assert result.exit_code == 0

    from papis.database import get_database

    db = get_database()
    (doc,) = db.query_dict({"author": "Euclid"})
    folder = doc.get_main_folder()
    assert folder is not None
    assert os.path.exists(folder)
    assert folder.endswith(os.path.join("math", "ancient", "elements"))


def test_add_subfolder_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    filename = tmp_library.create_random_file()
    result = cli_runner.invoke(
        cli,
        [
            "--set",
            "author",
            "Archimedes",
            "--set",
            "title",
            "On the Sphere and Cylinder",
            "--batch",
            "--subfolder",
            "greek/math",
            filename,
        ],
    )
    assert result.exit_code == 0

    from papis.database import get_database

    db = get_database()
    (doc,) = db.query_dict({"author": "Archimedes"})
    folder = doc.get_main_folder()
    assert folder is not None
    assert os.path.exists(folder)
    assert os.path.join("greek", "math") in folder


def test_add_subfolder_outside_base(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.add import run

    filename = tmp_library.create_random_file()
    with pytest.raises(ValueError, match="outside of directory"):
        run(
            [filename],
            data={"author": "Test", "title": "Escape"},
            subfolder="../../outside",
            batch=True,
        )


def test_add_run_missing_library(tmp_config: TemporaryConfiguration) -> None:
    import papis.config
    from papis.commands.add import run

    # Custom base path that does not exist
    with pytest.raises(NotADirectoryError, match="base path does not exist"):
        run(
            [],
            data={"author": "Test", "title": "No Base"},
            base_path=os.path.join(tmp_config.tmpdir, "nonexistent"),
            batch=True,
        )

    # Configured library path that does not exist
    lib_name = papis.config.get_lib_name()
    nonexistent_lib = os.path.join(tmp_config.tmpdir, "missing_lib")
    papis.config.set("dir", nonexistent_lib, section=lib_name)
    papis.config.set_lib_from_name(lib_name)

    with pytest.raises(
        NotADirectoryError, match=r"library '.*' directory does not exist"
    ):
        run([], data={"author": "Test", "title": "No Lib"}, batch=True)


def test_add_cli_missing_library_batch(tmp_config: TemporaryConfiguration) -> None:
    import papis.config
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    lib_name = papis.config.get_lib_name()
    nonexistent_lib = os.path.join(tmp_config.tmpdir, "batch_new_lib")
    papis.config.set("dir", nonexistent_lib, section=lib_name)
    papis.config.set_lib_from_name(lib_name)

    assert not os.path.exists(nonexistent_lib)

    result = cli_runner.invoke(
        cli, ["--set", "author", "Newton", "--set", "title", "Principia", "--batch"]
    )
    assert result.exit_code == 0
    assert os.path.exists(nonexistent_lib)


def test_add_cli_missing_library_interactive(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    import papis.config
    import papis.tui.utils
    import papis.utils
    from papis.commands.add import cli

    cli_runner = PapisRunner()

    lib_name = papis.config.get_lib_name()

    # User confirms creation
    nonexistent_lib_yes = os.path.join(tmp_config.tmpdir, "interactive_yes_lib")
    papis.config.set("dir", nonexistent_lib_yes, section=lib_name)
    papis.config.set_lib_from_name(lib_name)

    with monkeypatch.context() as m:
        m.setattr(papis.tui.utils, "confirm", lambda *args, **kwargs: True)
        m.setattr(
            papis.utils,
            "update_doc_from_data_interactively",
            lambda doc, d, name: doc.update(d),
        )
        result = cli_runner.invoke(
            cli,
            [
                "--set",
                "author",
                "Kepler",
                "--set",
                "title",
                "Astronomia Nova",  # spell: disable
            ],
        )
        assert result.exit_code == 0
        assert os.path.exists(nonexistent_lib_yes)

    # User denies creation
    nonexistent_lib_no = os.path.join(tmp_config.tmpdir, "interactive_no_lib")
    papis.config.set("dir", nonexistent_lib_no, section=lib_name)
    papis.config.set_lib_from_name(lib_name)

    with monkeypatch.context() as m:
        m.setattr(papis.tui.utils, "confirm", lambda *args, **kwargs: False)
        result = cli_runner.invoke(
            cli, ["--set", "author", "Galileo", "--set", "title", "Sidereus Nuncius"]
        )
        assert result.exit_code == 1
        assert not os.path.exists(nonexistent_lib_no)


def test_add_set_precedence_cli(
    tmp_library: TemporaryLibrary,
    make_fake_importer: Callable[..., None],
) -> None:
    """``--set`` overwrites importer data."""
    from papis.commands.add import cli

    cli_runner = PapisRunner()
    make_fake_importer({"author": "Bohm", "title": "My effect"}, [])

    filename = tmp_library.create_random_file()
    result = cli_runner.invoke(cli, ["--batch", "--set", "author", "Plato", filename])
    assert result.exit_code == 0

    import papis.database

    db = papis.database.get()
    (doc,) = db.query_dict({"author": "Plato"})

    assert doc["title"] == "My effect"

    files = doc.get_files()
    assert len(files) == 1
    assert os.path.exists(files[0])


def test_add_importer_files_cli(
    tmp_library: TemporaryLibrary,
    make_fake_importer: Callable[..., None],
) -> None:
    """Explicit files and files from the importer are both collected."""
    from papis.commands.add import cli

    cli_runner = PapisRunner()
    extra_file = tmp_library.create_random_file()
    make_fake_importer({"author": "Bohm", "title": "My effect"}, [extra_file])

    filename = tmp_library.create_random_file()
    result = cli_runner.invoke(cli, ["--batch", "--download-files", filename])
    assert result.exit_code == 0

    import papis.database

    db = papis.database.get()
    (doc,) = db.query_dict({"author": "Bohm"})

    files = doc.get_files()
    assert len(files) == 2
    assert all(os.path.exists(f) for f in files)


def test_add_no_importer_data_cli(
    tmp_library: TemporaryLibrary,
    make_fake_importer: Callable[..., None],
) -> None:
    """No document is created when importers provide no data and no file exists."""
    from papis.commands.add import cli

    cli_runner = PapisRunner()
    make_fake_importer({}, [])

    import papis.database

    db = papis.database.get()
    ndocs = len(db.get_all_documents())

    result = cli_runner.invoke(cli, ["--batch", "/path/that/does/not/exist.pdf"])
    assert result.exit_code == 0

    assert len(db.get_all_documents()) == ndocs
