from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from papis.testing import TemporaryConfiguration

# NOTE: stands in for 'fzf': chooses the line containing "target" and prints its
# index, like the "become(echo choose {+n})" binding does.
FAKE_FZF = """
import sys

lines = sys.stdin.buffer.read().decode().split("\\n")
print("choose", next(i for i, line in enumerate(lines) if "target" in line))
"""


@pytest.mark.parametrize("line_break", ["\n", "\r\n", "\n\n"])
def test_fzf_picker_line_breaks(
    tmp_config: TemporaryConfiguration,
    monkeypatch: pytest.MonkeyPatch,
    line_break: str,
) -> None:
    import papis.pick.fzf
    from papis.document import from_data

    popen = subprocess.Popen

    def fake_popen(command: list[str], **kwargs: Any) -> Any:
        return popen([sys.executable, "-c", FAKE_FZF], **kwargs)

    monkeypatch.setattr(papis.pick.fzf, "fzf_version", lambda exe: (0, 38, 0))
    monkeypatch.setattr(papis.pick.fzf.sp, "Popen", fake_popen)

    docs = [
        from_data({"title": "first", "author": f"A. One{line_break}B. Two"}),
        from_data({"title": "target", "author": "C. Three"}),
        from_data({"title": "last", "author": "D. Four"}),
    ]

    picked = papis.pick.fzf.FzfPicker()(docs)
    assert [doc["title"] for doc in picked] == ["target"]


@pytest.mark.parametrize(
    ("code", "fails"), [(0, False), (1, False), (2, True), (126, True), (130, False)]
)
def test_fzf_picker_exit_code(
    tmp_config: TemporaryConfiguration,
    monkeypatch: pytest.MonkeyPatch,
    code: int,
    fails: bool,
) -> None:
    import papis.pick.fzf
    from papis.exceptions import PickerError

    popen = subprocess.Popen

    def fake_popen(command: list[str], **kwargs: Any) -> Any:
        script = f"import sys; sys.exit({code})"
        return popen([sys.executable, "-c", script], **kwargs)

    monkeypatch.setattr(papis.pick.fzf, "fzf_version", lambda exe: (0, 38, 0))
    monkeypatch.setattr(papis.pick.fzf.sp, "Popen", fake_popen)

    # NOTE: more than fits in a pipe, so that writing fails when 'fzf' exits early
    items = ["a" * 100] * 20_000
    picker = papis.pick.fzf.FzfPicker[str]()
    if fails:
        with pytest.raises(PickerError):
            picker(items)
    else:
        assert picker(items) == []


def test_fzf_picker_failure_after_selection(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    import papis.pick.fzf
    from papis.exceptions import PickerError

    popen = subprocess.Popen
    opened: list[str] = []

    def fake_popen(command: list[str], **kwargs: Any) -> Any:
        script = "import sys; print('open 0'); sys.exit(2)"
        return popen([sys.executable, "-c", script], **kwargs)

    def fake_open(self: Any, docs: list[str]) -> list[str]:
        opened.extend(docs)
        return docs

    monkeypatch.setattr(papis.pick.fzf, "fzf_version", lambda exe: (0, 38, 0))
    monkeypatch.setattr(papis.pick.fzf.sp, "Popen", fake_popen)
    monkeypatch.setattr(papis.pick.fzf.Open, "run", fake_open)

    with pytest.raises(PickerError):
        papis.pick.fzf.FzfPicker[str]()(["a", "b"])
    assert not opened


@pytest.mark.parametrize(
    "version",
    [
        (0, 37, 0),
        FileNotFoundError("fzf"),
        subprocess.CalledProcessError(1, "fzf"),
        ValueError("not a version"),
    ],
)
def test_fzf_picker_unusable(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch, version: Any
) -> None:
    import papis.pick.fzf
    from papis.exceptions import PickerError

    def fake_fzf_version(exe: str) -> Any:
        if isinstance(version, Exception):
            raise version
        return version

    monkeypatch.setattr(papis.pick.fzf, "fzf_version", fake_fzf_version)

    with pytest.raises(PickerError):
        papis.pick.fzf.FzfPicker[str]()(["a", "b"])


def test_fzf_picker_cannot_start(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    import papis.pick.fzf
    from papis.exceptions import PickerError

    def fake_popen(command: list[str], **kwargs: Any) -> Any:
        raise PermissionError("fzf")

    monkeypatch.setattr(papis.pick.fzf, "fzf_version", lambda exe: (0, 60, 0))
    monkeypatch.setattr(papis.pick.fzf.sp, "Popen", fake_popen)

    with pytest.raises(PickerError):
        papis.pick.fzf.FzfPicker[str]()(["a", "b"])


def test_pick_unknown_picker(tmp_config: TemporaryConfiguration) -> None:
    from papis.exceptions import PickerError
    from papis.pick import pick

    with pytest.raises(PickerError, match="Failed to load picker 'unknown'"):
        pick(["a", "b"], picktool="unknown")


def test_papis_picker_without_tty(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    from papis.exceptions import PickerError
    from papis.pick.prompt_toolkit import PromptToolkitPicker

    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: False)

    picker = PromptToolkitPicker[str]()
    assert picker(["a"]) == ["a"]
    with pytest.raises(PickerError):
        picker(["a", "b"])


def test_papis_picker_without_input(
    tmp_config: TemporaryConfiguration, monkeypatch: pytest.MonkeyPatch
) -> None:
    import papis.tui.picker
    from papis.exceptions import PickerError
    from papis.pick.prompt_toolkit import PromptToolkitPicker

    def run(self: Any) -> None:
        raise EOFError

    # NOTE: a real application cannot be created without a terminal on Windows
    application = type("FakeApplication", (), {"run": run})

    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(
        papis.tui.picker, "PickerApplication", lambda *args: application()
    )

    with pytest.raises(PickerError):
        PromptToolkitPicker[str]()(["a", "b"])


def test_fetch_importers_picker_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from papis.exceptions import PickerError
    from papis.importer import Importer, fetch_importers

    def fetch(self: Importer) -> None:
        raise PickerError("no terminal")

    monkeypatch.setattr(Importer, "fetch", fetch)

    with pytest.raises(PickerError):
        fetch_importers([Importer(name="test", uri="test")])
