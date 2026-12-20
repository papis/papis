"""Search research papers in the Context.dev Scholar index.

The explorer sends one keyed search request per call to
``POST https://api.context.dev/v1/search`` with ``index.id`` set to
``scholar``. It does not paginate, download full texts, or query any other
metadata service.

Each paper keeps the matched passage in ``context_scholar_snippet``. That
passage is not an abstract. Scholar results have no authors, so no author
field is set.

Text and URLs in the response are untrusted. Text loses terminal control
characters and is kept on one line. Only absolute, credential-free http(s)
URLs are kept. Error messages are fixed text and never include the response
body or the API key.

Billing: each page of up to 10 papers costs 1 credit, rounded up per 10
papers. Empty pages are free. Requests are never retried, because a timeout
after the request was sent may already have been billed.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit

import click
import requests

import papis.logging
import papis.utils
from papis.document import Document, from_data
from papis.explorers import as_explorer

logger = papis.logging.get_logger(__name__)

SEARCH_URL = "https://api.context.dev/v1/search"
API_KEY_ENV_VAR = "CONTEXT_DEV_API_KEY"
REQUEST_TIMEOUT_SECONDS = 30
MIN_QUERY_LENGTH = 1
MAX_QUERY_LENGTH = 500
MIN_PAPERS_PER_REQUEST = 1
MAX_PAPERS_PER_REQUEST = 100
MAX_URL_LENGTH = 2048
FULL_TEXT_FORMATS = frozenset({"pdf", "html", "jats"})
DEFAULT_PAPERS_PER_REQUEST = 10
DEFAULT_SORT = "relevance"
SORT_CHOICES = ("relevance", "date_desc")

_STATUS_HINTS = {
    400: "The request was rejected as invalid.",
    401: "The API key was rejected.",
    402: "The organization does not have enough credits for this search.",
    403: (
        "The API key lacks permission for this search, or an organization "
        "policy blocks it."
    ),
    408: "The search did not finish in time. It was not retried.",
    429: "The request was rate limited. It was not retried.",
}

_TERMINAL_SEQUENCE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"  # CSI, such as colors
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC, such as window titles
    r"|\x1b[@-Z\\-_]"  # other two-character escapes
    r"|\x9b[0-?]*[ -/]*[@-~]"  # 8-bit CSI
)
_ISO_DATE_START = re.compile(r"\d{4}-\d{2}-\d{2}(?:$|[T ])")


class ContextScholarError(click.ClickException):
    """A Context Scholar search failed. Messages never contain the API key."""


def get_api_key() -> str:
    api_key = os.environ.get(API_KEY_ENV_VAR, "").strip()
    if not api_key:
        raise ContextScholarError(
            f"Set the {API_KEY_ENV_VAR} environment variable to use this explorer."
        )
    return api_key


def normalize_query(query: str) -> str:
    """Trim *query* and check its length before any request is made."""
    stripped = query.strip()
    if not MIN_QUERY_LENGTH <= len(stripped) <= MAX_QUERY_LENGTH:
        raise click.BadParameter(
            f"must be {MIN_QUERY_LENGTH} to {MAX_QUERY_LENGTH} characters "
            "after surrounding spaces are removed.",
            param_hint="--query",
        )
    return stripped


def build_request_body(
    query: str,
    *,
    limit: int,
    sort: str,
    date_from: str | None,
    date_to: str | None,
) -> dict[str, Any]:
    index: dict[str, Any] = {"id": "scholar", "sort": sort}
    date_range = {
        key: value for key, value in (("from", date_from), ("to", date_to)) if value
    }
    if date_range:
        index["date"] = date_range
    return {"query": query, "index": index, "limit": limit}


def _status_message(status: int) -> str:
    hint = _STATUS_HINTS.get(status)
    if hint is None:
        hint = (
            "Context.dev had a server error. It was not retried."
            if 500 <= status <= 599
            else "The response status was not expected."
        )
    return f"Context.dev search failed (HTTP {status}). {hint}"


def clean_text(value: object) -> str | None:
    """Return *value* as one line of printable text, or None if nothing is left."""
    if not isinstance(value, str):
        return None
    value = _TERMINAL_SEQUENCE.sub("", value)
    kept = [
        " " if char in "\t\r\n" else char
        for char in value
        if char in "\t\r\n" or not unicodedata.category(char).startswith("C")
    ]
    text = " ".join("".join(kept).split())
    return text or None


def safe_http_url(value: object) -> str | None:
    """Return *value* when it is an absolute http(s) URL without credentials."""
    if not isinstance(value, str) or not value or len(value) > MAX_URL_LENGTH:
        return None
    if any(
        char.isspace() or unicodedata.category(char).startswith("C") for char in value
    ):
        return None
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    if "@" in parts.netloc:
        return None
    return value


def parse_published_date(value: str | None) -> dt.date | None:
    """Return the calendar date at the start of an ISO 8601 value, or None."""
    if value is None or _ISO_DATE_START.match(value) is None:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


def search_scholar(
    query: str,
    *,
    api_key: str,
    limit: int = DEFAULT_PAPERS_PER_REQUEST,
    sort: str = DEFAULT_SORT,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Send one search request and return the payload, whose results are a list.

    Redirects are refused so the bearer token is never sent to another host.
    Nothing is retried: a failure after the request was sent may already have
    been billed. Error messages are fixed text and never include the response
    body or the API key.
    """
    query = normalize_query(query)
    if not MIN_PAPERS_PER_REQUEST <= limit <= MAX_PAPERS_PER_REQUEST:
        raise click.BadParameter(
            f"must be {MIN_PAPERS_PER_REQUEST} to {MAX_PAPERS_PER_REQUEST}.",
            param_hint="--max",
        )
    body = build_request_body(
        query, limit=limit, sort=sort, date_from=date_from, date_to=date_to
    )
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    try:
        with papis.utils.get_session() as session:
            response = session.post(
                SEARCH_URL,
                json=body,
                headers=headers,
                timeout=REQUEST_TIMEOUT_SECONDS,
                allow_redirects=False,
            )
    except requests.RequestException as exc:
        raise ContextScholarError(
            f"Context.dev request failed ({type(exc).__name__}). It was not retried. "
            "A request that reached the server may still have been billed."
        ) from None

    status = response.status_code
    if 300 <= status < 400:
        raise ContextScholarError(
            f"Context.dev answered with a redirect (HTTP {status}). "
            "Redirects are refused so the API key is not sent elsewhere."
        )
    if status != 200:
        raise ContextScholarError(_status_message(status))

    try:
        payload = response.json()
    except ValueError:
        raise ContextScholarError(
            "Context.dev returned a body that is not JSON."
        ) from None
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ContextScholarError(
            "Context.dev returned an unexpected response: "
            "'results' is missing or is not a list."
        )
    return payload


def paper_from_result(result: dict[str, Any]) -> dict[str, Any] | None:
    """Map a result's paper entity (type ``paper``, relation ``self``) to Papis data.

    Returns None when there is no such entity, or when it lacks a usable title
    or URL. Authors and abstracts are not part of the Scholar response, so they
    are never set.
    """
    entities = result.get("entities")
    if not isinstance(entities, list):
        return None
    paper = next(
        (
            entity
            for entity in entities
            if isinstance(entity, dict)
            and entity.get("type") == "paper"
            and entity.get("relation") == "self"
        ),
        None,
    )
    if paper is None:
        return None

    title = clean_text(paper.get("title")) or clean_text(result.get("title"))
    url = safe_http_url(paper.get("url")) or safe_http_url(result.get("url"))
    if title is None or url is None:
        return None

    data: dict[str, Any] = {"title": title, "url": url}

    for candidate in (paper.get("published_at"), result.get("published_at")):
        published = clean_text(candidate)
        published_on = parse_published_date(published)
        if published is not None and published_on is not None:
            data["year"] = str(published_on.year)
            data["context_scholar_published_at"] = published
            break

    paper_id = clean_text(paper.get("id"))
    if paper_id is not None:
        data["context_scholar_id"] = paper_id
        if paper_id.startswith("doi:"):
            doi = clean_text(paper_id.removeprefix("doi:"))
            if doi and " " not in doi:
                data["doi"] = doi

    snippet = clean_text(paper.get("snippet"))
    if snippet is not None:
        data["context_scholar_snippet"] = snippet

    full_text_url = safe_http_url(paper.get("full_text_url"))
    full_text_format = paper.get("full_text_format")
    if (
        full_text_url is not None
        and isinstance(full_text_format, str)
        and full_text_format in FULL_TEXT_FORMATS
    ):
        data["context_scholar_full_text_url"] = full_text_url
        data["context_scholar_full_text_format"] = full_text_format

    return data


@as_explorer("context-scholar")
@click.option(
    "-q",
    "--query",
    required=True,
    help=(
        f"Topic or question, {MIN_QUERY_LENGTH} to {MAX_QUERY_LENGTH} characters "
        "after surrounding spaces are removed."
    ),
)
@click.option(
    "--max",
    "-m",
    "max_results",
    default=DEFAULT_PAPERS_PER_REQUEST,
    show_default=True,
    type=click.IntRange(MIN_PAPERS_PER_REQUEST, MAX_PAPERS_PER_REQUEST),
    help="Papers to request in one call. Billed at 1 credit per 10 papers.",
)
@click.option(
    "--sort",
    type=click.Choice(SORT_CHOICES),
    default=DEFAULT_SORT,
    show_default=True,
    help="Ranking of the top 250 matches.",
)
@click.option(
    "--from-date",
    default=None,
    help="Earliest publish date, ISO 8601 (for example 2017-06-01).",
)
@click.option("--to-date", default=None, help="Latest publish date, ISO 8601.")
def cli(
    ctx: click.Context,
    query: str,
    max_results: int,
    sort: str,
    from_date: str | None,
    to_date: str | None,
) -> None:
    """
    Search research papers in the Context.dev Scholar index.

    This is a keyed, billed search. It needs the ``CONTEXT_DEV_API_KEY``
    environment variable and costs 1 credit per 10 papers. It makes one
    request, does not paginate, and does not download anything.

    .. code:: sh

        papis explore context-scholar -q 'attention mechanisms' \\
        export --format yaml --out papers.yaml

    """
    query = normalize_query(query)
    api_key = get_api_key()
    logger.info("Searching Context.dev Scholar (billed, up to %d papers).", max_results)
    payload = search_scholar(
        query,
        api_key=api_key,
        limit=max_results,
        sort=sort,
        date_from=from_date,
        date_to=to_date,
    )

    docs: list[Document] = []
    skipped = 0
    for result in payload["results"]:
        if len(docs) == max_results:
            break
        data = paper_from_result(result) if isinstance(result, dict) else None
        if data is None:
            skipped += 1
            continue
        docs.append(from_data(data=data))

    if skipped:
        logger.info("Skipped %d results without a complete paper record.", skipped)
    if payload.get("next_cursor"):
        logger.info("More results exist. This explorer does not follow next_cursor.")

    ctx.obj["documents"] += docs
    logger.info("Found %s documents.", len(docs))
