from __future__ import annotations

import re
import subprocess
import tempfile
from typing import Any

import pytest

from papis.testing import PapisRunner, TemporaryLibrary


def test_explore_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.explore import cli

    cli_runner = PapisRunner()

    result = cli_runner.invoke(cli, ["cmd", "ls"])
    assert result.exit_code == 0

    result = cli_runner.invoke(cli, ["lib", "krishnamurti"])
    assert result.exit_code == 0


def test_explore_bibtex_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.explore import cli

    cli_runner = PapisRunner()

    with tempfile.NamedTemporaryFile(delete=False, dir=tmp_library.tmpdir) as f:
        path = f.name

    result = cli_runner.invoke(
        cli, ["lib", "krishnamurti", "export", "--format", "bibtex", "--out", path]
    )
    assert result.exit_code == 0

    with open(path, encoding="utf-8") as fd:
        exported_bibtex = fd.read()

    assert exported_bibtex == (
        "@article{Freedom_from_th_J_Kri_2009,\n"
        "  author = {J. Krishnamurti},\n"
        "  title = {Freedom from the known},\n"
        "  year = {2009},\n"
        "}"
    )


def test_explore_yaml_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.explore import cli

    cli_runner = PapisRunner()

    with tempfile.NamedTemporaryFile(delete=False, dir=tmp_library.tmpdir) as f:
        path = f.name

    result = cli_runner.invoke(
        cli, ["lib", "popper", "export", "--format", "yaml", "--out", path]
    )
    assert result.exit_code == 0

    with open(path, encoding="utf-8") as fd:
        exported_yaml = fd.read()

    assert re.match(
        r"---\n"
        r"author: K. Popper\n"
        r"doi: 10.1021/ct5004252\n"
        r"papis_id: .*\n"
        r"title: The open society\n"
        r"volume: I\n",
        exported_yaml,
    )


def test_explore_citations_and_json_cli(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.explore import cli

    cli_runner = PapisRunner()

    with tempfile.NamedTemporaryFile(delete=False, dir=tmp_library.tmpdir) as f:
        path = f.name

    result = cli_runner.invoke(
        cli, ["citations", "krishnamurti", "export", "--format", "json", "--out", path]
    )
    assert result.exit_code == 0

    with open(path, encoding="utf-8") as fd:
        exported_json = fd.read()

    assert exported_json == "[]"


def test_explore_cmd_batch(tmp_library: TemporaryLibrary) -> None:
    from papis.commands.explore import cli

    cli_runner = PapisRunner()

    result = cli_runner.invoke(
        cli, ["lib", "krishnamurti", "cmd", "--batch", "sh -c 'exit 1'"]
    )
    assert result.exit_code == 0

    with pytest.raises(subprocess.CalledProcessError):
        cli_runner.invoke(cli, ["lib", "krishnamurti", "cmd", "sh -c 'exit 1'"])


@pytest.mark.parametrize(
    ("explorer", "target"),
    [
        ("crossref", "papis.explorers.crossref"),
        ("arxiv", "papis.arxiv"),
        ("dblp", "papis.dblp"),
        ("isbn", "papis.explorers.isbn"),
    ],
)
def test_explore_source_error(
    tmp_library: TemporaryLibrary,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    explorer: str,
    target: str,
) -> None:
    """A failed source query is logged and does not abort the command."""
    import importlib

    from papis.exceptions import SourceQueryError

    module = importlib.import_module(f"papis.explorers.{explorer}")
    target_module = importlib.import_module(target)

    def get_data(**kwargs: Any) -> Any:
        raise SourceQueryError("boom")

    monkeypatch.setattr(target_module, "get_data", get_data)

    with caplog.at_level("ERROR"):
        result = PapisRunner().invoke(module.cli, ["-q", "test"])

    assert result.exit_code == 0
    assert "boom" in caplog.text
