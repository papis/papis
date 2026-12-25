from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pytest

    from papis.testing import TemporaryLibrary


def test_citations_fetch_source_error(
    tmp_library: TemporaryLibrary,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed source query is logged and does not abort the citations command."""
    import papis.citations
    from papis.commands.citations import cli
    from papis.exceptions import SourceQueryError
    from papis.testing import PapisRunner

    def fetch_citations(doc: Any) -> Any:
        raise SourceQueryError("boom")

    monkeypatch.setattr(papis.citations, "fetch_citations", fetch_citations)

    with caplog.at_level("ERROR"):
        result = PapisRunner().invoke(cli, ["--all", "--fetch-citations"])

    assert result.exit_code == 0
    assert "boom" in caplog.text
