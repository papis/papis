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
