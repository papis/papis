"""Tests for the Context.dev Scholar explorer. All HTTP is mocked."""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING, Any

import click
import pytest
import requests
import requests.adapters

if TYPE_CHECKING:
    from pathlib import Path

    from papis.testing import TemporaryConfiguration

FAKE_API_KEY = "ctx_fake_test_key_not_real"
SEARCH_URL = "https://api.context.dev/v1/search"
PAPER_URL = "https://arxiv.org/abs/0000.0001"

FIXED_STATUS_MESSAGES = {
    400: "Context.dev search failed (HTTP 400). The request was rejected as invalid.",
    401: "Context.dev search failed (HTTP 401). The API key was rejected.",
    402: (
        "Context.dev search failed (HTTP 402). The organization does not have "
        "enough credits for this search."
    ),
    403: (
        "Context.dev search failed (HTTP 403). The API key lacks permission for "
        "this search, or an organization policy blocks it."
    ),
    408: (
        "Context.dev search failed (HTTP 408). The search did not finish in time. "
        "It was not retried."
    ),
    429: (
        "Context.dev search failed (HTTP 429). The request was rate limited. "
        "It was not retried."
    ),
    500: (
        "Context.dev search failed (HTTP 500). Context.dev had a server error. "
        "It was not retried."
    ),
}

ATTENTION_RESPONSE: dict[str, Any] = {
    "results": [
        {
            "url": "https://arxiv.org/abs/1706.03762",
            "title": "Attention Is All You Need",
            "description": "We propose a new simple network architecture.",
            "published_at": "2017-06-12T00:00:00.000Z",
            "entities": [
                {
                    "type": "paper",
                    "relation": "mention",
                    "title": "A paper cited by the result",
                },
                {
                    "type": "paper",
                    "relation": "self",
                    "id": "arxiv:1706.03762",
                    "url": "https://arxiv.org/abs/1706.03762",
                    "title": "Attention Is All You Need",
                    "snippet": (
                        "We propose a new simple network architecture, the "
                        "Transformer, based solely on attention mechanisms..."
                    ),
                    "published_at": "2017-06-12T00:00:00.000Z",
                    "full_text_url": "https://arxiv.org/pdf/1706.03762",
                    "full_text_format": "pdf",
                },
            ],
        }
    ],
    "next_cursor": None,
    "request_id": "test-request",
}


def _paper_result(
    paper_id: str = "arxiv:0000.0001",
    *,
    title: str = "A paper",
    url: str = PAPER_URL,
    **paper_fields: Any,
) -> dict[str, Any]:
    paper: dict[str, Any] = {
        "type": "paper",
        "relation": "self",
        "id": paper_id,
        "title": title,
        "url": url,
        **paper_fields,
    }
    return {
        "url": url,
        "title": title,
        "description": "",
        "published_at": None,
        "entities": [paper],
    }


class FakePost:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.sessions: list[requests.Session] = []
        self.response: FakeResponse | None = None
        self.error: BaseException | None = None

    def __call__(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


class FakeResponse:
    def __init__(self, status_code: int, payload: Any = None) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any real HTTP send or socket connection made by these tests."""

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("these tests must not open a network connection")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def fake_post(
    monkeypatch: pytest.MonkeyPatch, tmp_config: TemporaryConfiguration
) -> FakePost:
    fake = FakePost()
    fake.response = FakeResponse(200, ATTENTION_RESPONSE)

    def session_post(
        session: requests.Session, url: str, **kwargs: Any
    ) -> FakeResponse:
        fake.sessions.append(session)
        return fake(url, **kwargs)

    monkeypatch.setattr(requests.Session, "post", session_post)
    monkeypatch.setenv("CONTEXT_DEV_API_KEY", FAKE_API_KEY)
    return fake


def run_explore(args: list[str]) -> Any:
    from papis.commands.explore import cli as explore_cli
    from papis.testing import PapisRunner

    return PapisRunner().invoke(explore_cli, args)


def _export_args(out: Path, *extra: str) -> list[str]:
    return [
        "context-scholar",
        *extra,
        "export",
        "--format",
        "yaml",
        "--out",
        str(out),
    ]


def test_entry_point_is_registered() -> None:
    from papis.explorers import get_available_explorers

    assert "context-scholar" in get_available_explorers()


def test_missing_key_fails_before_request(
    fake_post: FakePost, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("CONTEXT_DEV_API_KEY")
    result = run_explore(_export_args(tmp_path / "scholar.yaml", "-q", "attention"))

    assert result.exit_code != 0
    assert "Set the CONTEXT_DEV_API_KEY environment variable" in result.stderr
    assert fake_post.calls == []


def test_request_contract(fake_post: FakePost) -> None:
    from papis.explorers.context_scholar import search_scholar

    search_scholar("attention", api_key=FAKE_API_KEY, limit=10)

    assert len(fake_post.calls) == 1
    call = fake_post.calls[0]
    assert call["url"] == SEARCH_URL
    assert call["json"] == {
        "query": "attention",
        "index": {"id": "scholar", "sort": "relevance"},
        "limit": 10,
    }
    assert call["headers"]["Authorization"] == f"Bearer {FAKE_API_KEY}"
    assert call["allow_redirects"] is False
    assert call["timeout"] > 0


def test_date_filter_and_sort_are_sent_in_index(fake_post: FakePost) -> None:
    from papis.explorers.context_scholar import search_scholar

    search_scholar(
        "attention",
        api_key=FAKE_API_KEY,
        sort="date_desc",
        date_from="2017-01-01",
        date_to="2017-12-31",
    )

    assert fake_post.calls[0]["json"]["index"] == {
        "id": "scholar",
        "sort": "date_desc",
        "date": {"from": "2017-01-01", "to": "2017-12-31"},
    }


@pytest.mark.parametrize(
    ("query", "accepted"),
    [
        ("   ", False),
        ("", False),
        ("x" * 501, False),
        ("x", True),
        ("x" * 500, True),
        ("  x  ", True),
    ],
)
def test_query_length_limits(
    fake_post: FakePost, tmp_path: Path, query: str, accepted: bool
) -> None:
    result = run_explore(_export_args(tmp_path / "scholar.yaml", "-q", query))

    if accepted:
        assert result.exit_code == 0, result.output
        assert len(fake_post.calls) == 1
        assert fake_post.calls[0]["json"]["query"] == query.strip()
    else:
        assert result.exit_code == 2
        assert fake_post.calls == []


def test_whitespace_query_is_rejected_before_any_request(fake_post: FakePost) -> None:
    from papis.explorers.context_scholar import search_scholar

    with pytest.raises(click.BadParameter):
        search_scholar("   \t ", api_key=FAKE_API_KEY)

    assert fake_post.calls == []


def test_paper_self_entity_is_mapped_without_invented_fields() -> None:
    from papis.explorers.context_scholar import paper_from_result

    data = paper_from_result(ATTENTION_RESPONSE["results"][0])

    assert data == {
        "title": "Attention Is All You Need",
        "url": "https://arxiv.org/abs/1706.03762",
        "year": "2017",
        "context_scholar_published_at": "2017-06-12T00:00:00.000Z",
        "context_scholar_id": "arxiv:1706.03762",
        "context_scholar_snippet": (
            "We propose a new simple network architecture, the Transformer, "
            "based solely on attention mechanisms..."
        ),
        "context_scholar_full_text_url": "https://arxiv.org/pdf/1706.03762",
        "context_scholar_full_text_format": "pdf",
    }
    assert "abstract" not in data
    assert "author" not in data


def test_results_without_paper_self_are_skipped() -> None:
    from papis.explorers.context_scholar import paper_from_result

    result = {
        "url": "https://example.com/post",
        "title": "A blog post",
        "entities": [{"type": "paper", "relation": "mention", "title": "x"}],
    }

    assert paper_from_result(result) is None


def test_doi_is_set_only_for_doi_ids() -> None:
    from papis.explorers.context_scholar import paper_from_result

    result = {
        "entities": [
            {
                "type": "paper",
                "relation": "self",
                "id": "doi:10.1000/xyz123",
                "title": "A paper",
                "url": "https://doi.org/10.1000/xyz123",
            }
        ]
    }
    data = paper_from_result(result)
    assert data is not None
    assert data["doi"] == "10.1000/xyz123"

    result["entities"][0]["id"] = "pmcid:PMC123456"
    data = paper_from_result(result)
    assert data is not None
    assert "doi" not in data


@pytest.mark.parametrize(
    "payload",
    [
        {"next_cursor": None},
        {"results": None, "next_cursor": None},
        {"results": "text", "next_cursor": None},
        {"results": {"title": "one"}, "next_cursor": None},
        {"results": 5, "next_cursor": None},
        ["results"],
        "text",
    ],
)
def test_results_must_be_a_list(fake_post: FakePost, payload: Any) -> None:
    from papis.explorers.context_scholar import ContextScholarError, search_scholar

    fake_post.response = FakeResponse(200, payload)

    with pytest.raises(ContextScholarError, match="unexpected response"):
        search_scholar("attention", api_key=FAKE_API_KEY)


def test_empty_results_list_is_a_valid_empty_answer(
    fake_post: FakePost, tmp_path: Path
) -> None:
    fake_post.response = FakeResponse(
        200, {"results": [], "next_cursor": None, "request_id": "r"}
    )
    out = tmp_path / "scholar.yaml"

    result = run_explore(_export_args(out, "-q", "attention"))

    assert result.exit_code == 0, result.output
    assert len(fake_post.calls) == 1
    assert "context_scholar_id:" not in (
        out.read_text(encoding="utf-8") if out.exists() else ""
    )


@pytest.mark.parametrize(
    "entities", [5, "paper", {"type": "paper", "relation": "self"}, None, True]
)
def test_non_list_entities_are_ignored(entities: Any) -> None:
    from papis.explorers.context_scholar import paper_from_result

    result = {"title": "T", "url": PAPER_URL, "entities": entities}

    assert paper_from_result(result) is None


def test_non_list_items_inside_entities_are_ignored() -> None:
    from papis.explorers.context_scholar import paper_from_result

    result = {
        "title": "T",
        "url": PAPER_URL,
        "entities": [5, "x", None, _paper_result()["entities"][0]],
    }

    data = paper_from_result(result)
    assert data is not None
    assert data["context_scholar_id"] == "arxiv:0000.0001"


def test_malformed_results_are_skipped_in_export(
    fake_post: FakePost, tmp_path: Path
) -> None:
    fake_post.response = FakeResponse(
        200,
        {
            "results": [
                5,
                None,
                "text",
                ["list"],
                {"title": "T", "url": PAPER_URL, "entities": 5},
                _paper_result("arxiv:1"),
            ],
            "next_cursor": None,
        },
    )
    out = tmp_path / "scholar.yaml"

    result = run_explore(_export_args(out, "-q", "attention"))

    assert result.exit_code == 0, result.output
    assert out.read_text(encoding="utf-8").count("context_scholar_id:") == 1


@pytest.mark.parametrize(
    "result",
    [
        {
            "url": PAPER_URL,
            "entities": [
                {"type": "paper", "relation": "self", "id": "arxiv:1", "url": PAPER_URL}
            ],
        },
        {
            "title": "T",
            "entities": [
                {
                    "type": "paper",
                    "relation": "self",
                    "title": "T",
                    "url": "javascript:alert(1)",
                }
            ],
        },
        {
            "url": PAPER_URL,
            "entities": [{"type": "paper", "relation": "self", "title": "\x1b[0m"}],
        },
    ],
)
def test_incomplete_records_are_skipped(result: dict[str, Any]) -> None:
    from papis.explorers.context_scholar import paper_from_result

    assert paper_from_result(result) is None


def test_optional_fields_are_omitted_not_blanked() -> None:
    from papis.explorers.context_scholar import paper_from_result

    data = paper_from_result(
        _paper_result(
            "arxiv:1", snippet="   ", full_text_url="", published_at="", id=""
        )
    )

    assert data is not None
    assert set(data) == {"title", "url"}
    assert all(isinstance(value, str) and value for value in data.values())


@pytest.mark.parametrize(
    "value",
    [
        "https://arxiv.org/abs/1706.03762",
        "http://example.org/a?b=1#c",
        "HTTPS://example.org/upper-scheme",
    ],
)
def test_safe_http_urls_are_kept(value: str) -> None:
    from papis.explorers.context_scholar import safe_http_url

    assert safe_http_url(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "javascript:alert(1)",
        "ftp://example.org/file",
        "/relative/path",
        "//example.org/a",
        "https://",
        "https://user:secret@example.org/a",
        "https://user@example.org/a",
        "https://example.org/a b",
        "https://example.org/\x1b[31m",
        "https://example.org/\u202eevil",
        "https://[::1/x",
        "https://example.org:notaport/",
        "",
        None,
        5,
    ],
)
def test_unsafe_urls_are_dropped(value: object) -> None:
    from papis.explorers.context_scholar import safe_http_url

    assert safe_http_url(value) is None


def test_paper_url_falls_back_to_result_url_when_unsafe() -> None:
    from papis.explorers.context_scholar import paper_from_result

    result = {
        "url": PAPER_URL,
        "title": "T",
        "entities": [
            {
                "type": "paper",
                "relation": "self",
                "title": "T",
                "url": "javascript:alert(1)",
            }
        ],
    }

    data = paper_from_result(result)
    assert data is not None
    assert data["url"] == PAPER_URL


@pytest.mark.parametrize(
    "full_text_url",
    ["javascript:alert(1)", "https://user:pw@example.org/a.pdf", "/relative.pdf"],
)
def test_unsafe_full_text_url_is_dropped_but_paper_is_kept(full_text_url: str) -> None:
    from papis.explorers.context_scholar import paper_from_result

    data = paper_from_result(
        _paper_result("arxiv:1", full_text_url=full_text_url, full_text_format="pdf")
    )

    assert data is not None
    assert data["url"] == PAPER_URL
    assert "context_scholar_full_text_url" not in data
    assert "context_scholar_full_text_format" not in data


@pytest.mark.parametrize("fmt", ["exe", ["pdf"], None])
def test_unknown_full_text_format_drops_the_full_text_pair(fmt: Any) -> None:
    from papis.explorers.context_scholar import paper_from_result

    data = paper_from_result(
        _paper_result(
            "arxiv:1", full_text_url="https://arxiv.org/pdf/1", full_text_format=fmt
        )
    )

    assert data is not None
    assert "context_scholar_full_text_url" not in data


def test_terminal_controls_and_bidi_marks_are_stripped() -> None:
    from papis.explorers.context_scholar import paper_from_result

    data = paper_from_result(
        _paper_result(
            "arxiv:0000.0001\x1b[31m",
            title="Title\x1b[31m RED\x1b[0m\x07 \u202e reversed",
            snippet="\x1b]0;evil title\x07Passage\x1b[2K with\tTAB\nnewline",
        )
    )

    assert data is not None
    assert data["title"] == "Title RED reversed"
    assert data["context_scholar_snippet"] == "Passage with TAB newline"
    assert data["context_scholar_id"] == "arxiv:0000.0001"
    assert all(value.isprintable() for value in data.values())


@pytest.mark.parametrize(
    ("published_at", "year"),
    [
        ("2017-06-12T00:00:00.000Z", "2017"),
        ("2017-06-12", "2017"),
        ("2017", None),
        ("unknown", None),
        ("2017-13-45T00:00:00Z", None),
        ("20170612", None),
        ("", None),
        (None, None),
        (2017, None),
    ],
)
def test_year_is_only_taken_from_a_real_date(
    published_at: Any, year: str | None
) -> None:
    from papis.explorers.context_scholar import paper_from_result

    data = paper_from_result(_paper_result("arxiv:1", published_at=published_at))

    assert data is not None
    assert data.get("year") == year
    if year is None:
        assert "context_scholar_published_at" not in data


def test_timeout_is_not_retried(fake_post: FakePost) -> None:
    from papis.explorers.context_scholar import ContextScholarError, search_scholar

    fake_post.error = requests.Timeout("read timed out")

    with pytest.raises(ContextScholarError) as info:
        search_scholar("attention", api_key=FAKE_API_KEY)

    assert len(fake_post.calls) == 1
    assert str(info.value) == (
        "Context.dev request failed (Timeout). It was not retried. "
        "A request that reached the server may still have been billed."
    )


def test_transport_error_never_echoes_the_key(fake_post: FakePost) -> None:
    from papis.explorers.context_scholar import ContextScholarError, search_scholar

    fake_post.error = requests.ConnectionError(
        f"could not reach {SEARCH_URL} with key {FAKE_API_KEY}"
    )

    with pytest.raises(ContextScholarError) as info:
        search_scholar("attention", api_key=FAKE_API_KEY)

    assert "ConnectionError" in str(info.value)
    assert FAKE_API_KEY not in str(info.value)


@pytest.mark.parametrize("status", sorted(FIXED_STATUS_MESSAGES))
def test_failure_statuses_are_sent_once_with_fixed_text(
    fake_post: FakePost, status: int
) -> None:
    from papis.explorers.context_scholar import ContextScholarError, search_scholar

    fake_post.response = FakeResponse(status, {"error_code": "X", "message": "nope"})

    with pytest.raises(ContextScholarError) as info:
        search_scholar("attention", api_key=FAKE_API_KEY)

    assert len(fake_post.calls) == 1
    assert str(info.value) == FIXED_STATUS_MESSAGES[status]


def test_408_message_does_not_claim_the_request_was_billed(
    fake_post: FakePost,
) -> None:
    from papis.explorers.context_scholar import ContextScholarError, search_scholar

    fake_post.response = FakeResponse(408, {"error_code": "REQUEST_TIMEOUT"})

    with pytest.raises(ContextScholarError) as info:
        search_scholar("attention", api_key=FAKE_API_KEY)

    assert "billed" not in str(info.value)


@pytest.mark.parametrize("status", [401, 403, 500])
def test_error_body_is_never_echoed(fake_post: FakePost, status: int) -> None:
    from papis.explorers.context_scholar import ContextScholarError, search_scholar

    hostile = {
        "error_code": "E" * 195 + FAKE_API_KEY,
        "message": ("\x1b]0;owned\x07\x1b[31m" + FAKE_API_KEY + "\x1b[0m " + "z" * 300),
    }
    fake_post.response = FakeResponse(status, hostile)

    with pytest.raises(ContextScholarError) as info:
        search_scholar("attention", api_key=FAKE_API_KEY)

    message = str(info.value)
    assert message == FIXED_STATUS_MESSAGES[status]
    assert "owned" not in message
    assert "\x1b" not in message
    assert "\x07" not in message
    for size in range(6, len(FAKE_API_KEY) + 1):
        assert FAKE_API_KEY[:size] not in message


def test_redirects_are_refused(fake_post: FakePost) -> None:
    from papis.explorers.context_scholar import ContextScholarError, search_scholar

    fake_post.response = FakeResponse(302)

    with pytest.raises(ContextScholarError, match="HTTP 302"):
        search_scholar("attention", api_key=FAKE_API_KEY)

    assert len(fake_post.calls) == 1
    assert fake_post.calls[0]["allow_redirects"] is False


def test_non_json_body_fails(fake_post: FakePost) -> None:
    from papis.explorers.context_scholar import ContextScholarError, search_scholar

    fake_post.response = FakeResponse(200, None)

    with pytest.raises(ContextScholarError, match="not JSON"):
        search_scholar("attention", api_key=FAKE_API_KEY)


def test_next_cursor_is_not_followed(fake_post: FakePost, tmp_path: Path) -> None:
    fake_post.response = FakeResponse(
        200, {**ATTENTION_RESPONSE, "next_cursor": "opaque-cursor"}
    )

    result = run_explore(_export_args(tmp_path / "scholar.yaml", "-q", "attention"))

    assert result.exit_code == 0, result.output
    assert len(fake_post.calls) == 1
    assert "opaque-cursor" not in fake_post.calls[0]["json"].values()


def test_export_is_capped_to_max(fake_post: FakePost, tmp_path: Path) -> None:
    fake_post.response = FakeResponse(
        200,
        {
            "results": [
                _paper_result(
                    f"arxiv:0000.000{i}",
                    title=f"Paper {i}",
                    url=f"https://arxiv.org/abs/0000.000{i}",
                )
                for i in range(5)
            ],
            "next_cursor": None,
        },
    )
    out = tmp_path / "scholar.yaml"

    result = run_explore(_export_args(out, "-q", "attention", "--max", "2"))

    assert result.exit_code == 0, result.output
    assert out.read_text(encoding="utf-8").count("context_scholar_id:") == 2


@pytest.mark.parametrize("value", ["0", "101"])
def test_max_results_is_bounded(
    fake_post: FakePost, tmp_path: Path, value: str
) -> None:
    result = run_explore(
        _export_args(tmp_path / "scholar.yaml", "-q", "attention", "--max", value)
    )

    assert result.exit_code == 2
    assert fake_post.calls == []


def test_export_end_to_end(fake_post: FakePost, tmp_path: Path) -> None:
    out = tmp_path / "scholar.yaml"

    result = run_explore(_export_args(out, "-q", "attention mechanisms"))

    assert result.exit_code == 0, result.output
    assert len(fake_post.calls) == 1
    exported = out.read_text(encoding="utf-8")
    assert "title: Attention Is All You Need" in exported
    assert "context_scholar_snippet:" in exported
    assert "abstract" not in exported
    assert "author" not in exported


def test_requests_go_through_papis_session(fake_post: FakePost) -> None:
    import papis.config
    from papis.explorers.context_scholar import search_scholar

    search_scholar("attention", api_key=FAKE_API_KEY)

    assert len(fake_post.sessions) == 1
    session = fake_post.sessions[0]
    assert isinstance(session, requests.Session)
    assert session.headers["User-Agent"] == papis.config.getstring("user-agent")


def test_session_uses_downloader_proxy_from_config(fake_post: FakePost) -> None:
    import papis.config
    from papis.explorers.context_scholar import search_scholar

    proxy = "http://proxy.invalid:8080"
    papis.config.set("downloader-proxy", proxy)

    search_scholar("attention", api_key=FAKE_API_KEY)

    assert fake_post.sessions[0].proxies == {"http": proxy, "https": proxy}


def test_session_does_not_retry_or_follow_redirects(fake_post: FakePost) -> None:
    from papis.explorers.context_scholar import search_scholar

    search_scholar("attention", api_key=FAKE_API_KEY)

    session = fake_post.sessions[0]
    adapter = session.get_adapter(SEARCH_URL)
    assert isinstance(adapter, requests.adapters.HTTPAdapter)
    assert adapter.max_retries.total == 0
    assert fake_post.calls[0]["allow_redirects"] is False


def test_each_search_uses_one_papis_session(
    fake_post: FakePost, monkeypatch: pytest.MonkeyPatch
) -> None:
    import papis.utils
    from papis.explorers.context_scholar import search_scholar

    created: list[requests.Session] = []
    original = papis.utils.get_session

    def counting_get_session() -> requests.Session:
        session = original()
        created.append(session)
        return session

    monkeypatch.setattr(papis.utils, "get_session", counting_get_session)

    search_scholar("attention", api_key=FAKE_API_KEY)

    assert len(created) == 1
    assert fake_post.sessions == created


def test_network_guard_refuses_real_http() -> None:
    with pytest.raises(AssertionError, match="network"):
        requests.Session().get(SEARCH_URL, timeout=5)


def test_search_defaults_come_from_shared_constants(
    fake_post: FakePost, tmp_path: Path
) -> None:
    from papis.explorers.context_scholar import (
        DEFAULT_PAPERS_PER_REQUEST,
        DEFAULT_SORT,
        search_scholar,
    )

    search_scholar("attention", api_key=FAKE_API_KEY)
    body = fake_post.calls[0]["json"]
    assert body["limit"] == DEFAULT_PAPERS_PER_REQUEST
    assert body["index"]["sort"] == DEFAULT_SORT

    result = run_explore(_export_args(tmp_path / "scholar.yaml", "-q", "attention"))
    assert result.exit_code == 0, result.output
    assert fake_post.calls[1]["json"]["limit"] == DEFAULT_PAPERS_PER_REQUEST
    assert fake_post.calls[1]["json"]["index"]["sort"] == DEFAULT_SORT
