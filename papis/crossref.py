from __future__ import annotations

import re
from functools import cache
from typing import TYPE_CHECKING, Any

import papis.config
import papis.logging
from papis.exceptions import SourceQueryError

if TYPE_CHECKING:
    from papis.document import KeyConversionPair

logger = papis.logging.get_logger(__name__)

# NOTE: the API JSON format is maintained at
#   https://github.com/CrossRef/rest-api-doc/blob/master/api_format.md

#: Base URL for DOIs.
DOI_ORG_URL = "https://doi.org/"

#: DOI-shaped text, including the URL representation of a DOI (i.e. percent-encoded
#: characters). The pattern cannot detect the end of a DOI when, in an URL, it is
#: followed by a path segment (e.g. ``/full``).
#: See: https://www.crossref.org/blog/dois-and-matching-regular-expressions/
DOI_PATTERN = r"10\.\d{4,9}/[^\s\"'<>&?#]+"


def find_doi(text: str) -> str | None:
    """Extract a DOI from *text*, or ``None``."""
    match = re.compile(DOI_PATTERN).search(text)
    if match is not None:
        return match.group(0).rstrip(").,;")

    from doi import find_doi_in_text

    return find_doi_in_text(text)


#: Filters used to narrow Crossref works queries. The official list of filters
#: can be found in the
#: `REST API documentation <https://github.com/CrossRef/rest-api-doc#filter-names>`__.
CROSSREF_FILTER_NAMES = frozenset([
    "has-funder",
    "funder",
    "location",
    "prefix",
    "member",
    "from-index-date",
    "until-index-date",
    "from-deposit-date",
    "until-deposit-date",
    "from-update-date",
    "until-update-date",
    "from-created-date",
    "until-created-date",
    "from-pub-date",
    "until-pub-date",
    "from-online-pub-date",
    "until-online-pub-date",
    "from-print-pub-date",
    "until-print-pub-date",
    "from-posted-date",
    "until-posted-date",
    "from-accepted-date",
    "until-accepted-date",
    "has-license",
    "license-url",
    "license-version",
    "license-delay",
    "has-full-text",
    "full-text-version",
    "full-text-type",
    "full-text-application",
    "has-references",
    "reference-visibility",
    "has-archive",
    "archive",
    "has-orcid",
    "has-authenticated-orcid",
    "orcid",
    "issn",
    "isbn",
    "type",
    "directory",
    "doi",
    "updates",
    "is-update",
    "has-update-policy",
    "container-title",
    "category-name",
    "type",
    "type-name",
    "award-number",
    "award-funder",
    "has-assertion",
    "assertion-group",
    "assertion",
    "has-affiliation",
    "alternative-id",
    "article-number",
    "has-abstract",
    "has-clinical-trial-number",
    "content-domain",
    "has-content-domain",
    "has-domain-restriction",
    "has-relation",
    "relation-type",
    "relation-object",
])

#: Document types accepted by the Crossref API. The official list can be found
#: in the `REST API documentation <https://api.crossref.org/types>`__.
CROSSREF_TYPES = frozenset([
    "book-section",
    "monograph",
    "report-component",
    "report",
    "peer-review",
    "book-track",
    "journal-article",
    "book-part",
    "other",
    "book",
    "journal-volume",
    "book-set",
    "reference-entry",
    "proceedings-article",
    "journal",
    "component",
    "book-chapter",
    "proceedings-series",
    "report-series",
    "proceedings",
    "database",
    "standard",
    "reference-book",
    "posted-content",
    "journal-issue",
    "dissertation",
    "grant",
    "dataset",
    "book-series",
    "edited-book",
])

#: Fields by which Crossref queries can be sorted by. The official list can be
#: found in the
#: `REST API documentation <https://github.com/CrossRef/rest-api-doc#sorting>`__.
CROSSREF_SORT_VALUES = frozenset([
    "relevance",
    "score",
    "updated",
    "deposited",
    "indexed",
    "published",
    "published-print",
    "published-online",
    "issued",
    "is-referenced-by-count",
    "references-count",
])

#: Sorting order. The official list can be found in the
#: `REST API documentation <https://github.com/CrossRef/rest-api-doc#sorting>`__.
CROSSREF_ORDER_VALUES = frozenset(["asc", "desc"])

#: A mapping of Crossref types (see :data:`CROSSREF_TYPES`) to BibTeX types. This
#: mapping is not official in any way and is just used by Papis.
CROSSREF_TO_BIBTEX_CONVERTER = {
    # NOTE: keep order the same as `CROSSREF_TYPES`, which is the order in the
    # Crossref documentation, for easy comparison.
    "book-section": "inbook",
    "monograph": "book",
    "report-component": "incollection",
    "report": "report",
    "peer-review": "article",
    "book-track": "inbook",
    "journal-article": "article",
    "book-part": "inbook",
    "other": "misc",
    "book": "book",
    "journal-volume": "collection",
    "book-set": "mvcollection",
    "reference-entry": "inreference",
    "proceedings-article": "inproceedings",
    "journal": "collection",
    "component": "incollection",
    "book-chapter": "inbook",
    "proceedings-series": "mvproceedings",
    "report-series": "mvcollection",
    "proceedings": "proceedings",
    "database": "misc",
    "standard": "report",
    "reference-book": "reference",
    "posted-content": "online",
    "journal-issue": "collection",
    "dissertation": "thesis",
    "grant": "misc",
    "dataset": "dataset",
    "book-series": "incollection",
    "edited-book": "book",
}

#: A mapping of BibTeX types to Crossref types (see :data:`CROSSREF_TYPES`). Crossref
#: types are many-to-one with BibTeX types (see :data:`CROSSREF_TO_BIBTEX_CONVERTER`),
#: so every entry here is chosen among the Crossref types that convert back to the same
#: "BibTeX type.
BIBTEX_TO_CROSSREF_CONVERTER = {
    "article": "journal-article",
    "book": "book",
    "collection": "journal",
    "dataset": "dataset",
    "inbook": "book-chapter",
    "incollection": "component",
    "inproceedings": "proceedings-article",
    "conference": "proceedings-article",
    "misc": "other",
    "online": "posted-content",
    "electronic": "posted-content",
    "www": "posted-content",
    "mvcollection": "book-set",
    "mvproceedings": "proceedings-series",
    "proceedings": "proceedings",
    "reference": "reference-book",
    "inreference": "reference-entry",
    "report": "report",
    "techreport": "report",
    "thesis": "dissertation",
    "mastersthesis": "dissertation",
    "phdthesis": "dissertation",
}


def _crossref_date_parts(entry: dict[str, Any] | None, i: int = 0) -> int | None:
    if entry is None:
        return None

    date_parts = entry.get("date-parts")
    if date_parts is None:
        return date_parts

    assert len(date_parts) == 1
    (parts,) = date_parts

    # NOTE: dates can also be partial, where only the year is required
    if not (0 <= i < len(parts)):
        return None

    return int(parts[i]) if parts[i] is not None else None


def _crossref_link(entry: list[dict[str, str]]) -> str | None:
    if len(entry) == 1:
        return entry[0]["URL"]

    links = [
        # NOTE: using the 'similarity-checking' label here is just a heuristic,
        # since that seemed to be the better choice in some examples
        resource.get("URL")
        for resource in entry
        if resource.get("intended-application") == "similarity-checking"
    ]

    return links[0] if links else None


@cache
def _get_crossref_key_conversion() -> list[KeyConversionPair]:
    from papis.document import EmptyKeyConversion, KeyConversionPair

    # NOTE: fields checked against the official API format
    # https://github.com/CrossRef/rest-api-doc/blob/583a8dbad0a063da4aa5ec319df33130a26ef650/api_format.md
    return [
        KeyConversionPair("DOI", [{"key": "doi", "action": None}]),
        KeyConversionPair("URL", [{"key": "url", "action": None}]),
        KeyConversionPair(
            "author",
            [
                {
                    "key": "author_list",
                    "action": lambda authors: [
                        {k: a.get(k) for k in ["given", "family", "affiliation"]}
                        for a in authors
                    ],
                }
            ],
        ),
        KeyConversionPair(
            "container-title", [{"key": "journal", "action": lambda x: x[0]}]
        ),
        KeyConversionPair("issue", [EmptyKeyConversion]),
        # "issued": {"key": "",},
        KeyConversionPair("language", [EmptyKeyConversion]),
        KeyConversionPair("abstract", [EmptyKeyConversion]),
        KeyConversionPair(
            "ISBN",
            [{"key": "isbn", "action": lambda x: x[0] if isinstance(x, list) else x}],
        ),
        KeyConversionPair(
            "isbn-type",
            [
                {
                    "key": "isbn",
                    "action": lambda x: next(i for i in x if i["type"] == "electronic")[
                        "value"
                    ],
                }
            ],
        ),
        KeyConversionPair(
            "page",
            [
                {
                    "key": "pages",
                    "action": lambda p: re.sub(r"(-[^-])", r"-\1", p),
                }
            ],
        ),
        KeyConversionPair(
            "link",
            [
                {
                    "key": str(papis.config.getstring("doc-url-key-name")),
                    "action": lambda x: _crossref_link(x),  # ruff:ignore[unnecessary-lambda]
                }
            ],
        ),
        KeyConversionPair(
            "issued",
            [
                {"key": "year", "action": lambda x: _crossref_date_parts(x, 0)},
                {"key": "month", "action": lambda x: _crossref_date_parts(x, 1)},
            ],
        ),
        KeyConversionPair(
            "published-online",
            [
                {"key": "year", "action": lambda x: _crossref_date_parts(x, 0)},
                {"key": "month", "action": lambda x: _crossref_date_parts(x, 1)},
            ],
        ),
        KeyConversionPair(
            "published-print",
            [
                {"key": "year", "action": lambda x: _crossref_date_parts(x, 0)},
                {"key": "month", "action": lambda x: _crossref_date_parts(x, 1)},
            ],
        ),
        KeyConversionPair("publisher", [EmptyKeyConversion]),
        KeyConversionPair(
            "reference",
            [
                {
                    "key": "citations",
                    "action": lambda cs: [
                        {
                            key.lower(): c[key]
                            for key in set(c) - {"key", "doi-asserted-by"}
                        }
                        for c in cs
                    ],
                }
            ],
        ),
        KeyConversionPair("title", [{"key": None, "action": lambda t: " ".join(t)}]),  # ruff:ignore[unnecessary-lambda]
        KeyConversionPair(
            "type", [{"key": None, "action": lambda t: CROSSREF_TO_BIBTEX_CONVERTER[t]}]
        ),
        KeyConversionPair("volume", [EmptyKeyConversion]),
        KeyConversionPair(
            "event",
            [  # Conferences
                {"key": "venue", "action": lambda x: x.get("location")},
                {"key": "booktitle", "action": lambda x: x.get("name")},
                {
                    "key": "year",
                    "action": lambda x: _crossref_date_parts(x.get("start"), 0),
                },
                {
                    "key": "month",
                    "action": lambda x: _crossref_date_parts(x.get("start"), 1),
                },
            ],
        ),
    ]


def crossref_data_to_papis_data(data: dict[str, Any]) -> dict[str, Any]:
    from papis.document import author_list_to_author, keyconversion_to_data

    key_conversion = _get_crossref_key_conversion()
    new_data = keyconversion_to_data(key_conversion, data)

    # ensure that author_list and author are consistent
    new_data["author"] = author_list_to_author(new_data)

    # special cleanup for journals that use `article-number` as the page number
    # xref: https://github.com/papis/papis/issues/1019
    #       https://github.com/papis/papis/issues/1151
    #       https://github.com/JabRef/jabref/issues/7019
    #       https://journals.aps.org/pra/articleid
    if "pages" not in new_data:
        article_number = data.get("article-number", None)
        if article_number:
            new_data["pages"] = article_number

    return new_data


def _get_crossref_works(**kwargs: Any) -> dict[str, Any] | list[dict[str, Any]] | None:
    import habanero

    from papis import PAPIS_USER_AGENT

    cr = habanero.Crossref(
        # TODO: Check if this is an acceptable value for the field. From the
        # documentation, `mailto` is just meant to act as a contact point?
        mailto="https://github.com/papis/papis/issues",
        ua_string=PAPIS_USER_AGENT,
    )

    return cr.works(**kwargs)


def get_data(
    query: str = "",
    author: str = "",
    title: str = "",
    dois: list[str] | None = None,
    max_results: int = 0,
    filters: dict[str, Any] | None = None,
    sort: str = "score",
    order: str = "desc",
) -> list[dict[str, Any]]:
    assert sort in CROSSREF_SORT_VALUES, "Sort value not valid"
    assert order in CROSSREF_ORDER_VALUES, "Order value not valid"

    if dois is None:
        dois = []

    if filters is None:
        filters = {}

    if filters:
        unknown_filters = set(filters) - CROSSREF_FILTER_NAMES
        if unknown_filters:
            raise ValueError(
                "Unknown filters '{}'. Filter keys must be one of '{}'".format(
                    "', '".join(unknown_filters), "', '".join(CROSSREF_FILTER_NAMES)
                )
            )
    data = {
        "query": query,
        "query_author": author,
        "ids": dois,
        "query_title": title,
        "limit": max_results,
    }

    kwargs = {key: data[key] for key in data if data[key]}
    if not dois:
        kwargs.update({"sort": sort, "order": order})
    try:
        results = _get_crossref_works(filter=filters, **kwargs)
    except Exception as exc:
        # NOTE: habanero can raise its own RequestError or httpx.HTTPStatusError, which
        # carry the `status_code` in different places
        status = getattr(exc, "status_code", None)
        if status is None:
            status = getattr(getattr(exc, "response", None), "status_code", None)

        if dois and status in {404, 410}:
            return []

        raise SourceQueryError(f"Could not query Crossref: {exc}") from exc

    if isinstance(results, list):
        docs = [d["message"] for d in results]
    elif isinstance(results, dict):
        if "message" not in results:
            logger.debug("Unexpected response from Crossref: missing 'message' key.")
            raise SourceQueryError(
                "Could not query Crossref: unexpected response from the API."
            )
        message = results["message"]
        if "items" in message:
            docs = message["items"]
        else:
            docs = [message]
    else:
        logger.debug(
            "Unexpected response from Crossref: expected a 'list' or 'dict', got '%s'.",
            type(results).__name__,
        )
        raise SourceQueryError(
            "Could not query Crossref: unexpected response from the API."
        )

    logger.debug("Retrieved %s documents.", len(docs))
    return [crossref_data_to_papis_data(d) for d in docs]


def doi_to_data(doi_string: str) -> dict[str, Any]:
    """Search through Crossref and get the document metadata.

    :param doi_string: DOI or an url that contains a DOI.
    :returns: dictionary containing the data.
    :raises ValueError: if no data could be retrieved for the DOI.
    """
    from doi import get_clean_doi

    doi_string = get_clean_doi(doi_string)
    results = get_data(dois=[doi_string])
    if results:
        return results[0]

    raise ValueError(f"Could not retrieve data for DOI '{doi_string}' from Crossref")
