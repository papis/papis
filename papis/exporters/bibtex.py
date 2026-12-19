from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

import papis.logging

if TYPE_CHECKING:
    from papis.document import Document

logger = papis.logging.get_logger(__name__)

_CASE_WORD_RE = re.compile(r"(?<!\\)(?:\b|(?<=\d))[^\W\d_]+")

# NOTE: These are the fields marked as `[titlecase]` in `biblatex.def`, so we
# keep them here as well. We might want to make this configurable..
BIBTEX_PROTECT_CASE_FIELDS = frozenset({
    # title-like fields
    "title",
    "subtitle",
    "origtitle",
    "shorttitle",
    "titleaddon",
    "booktitle",
    "booksubtitle",
    "booktitleaddon",
    "maintitle",
    "mainsubtitle",
    "maintitleaddon",
    "journal",
    "journaltitle",
    "journalsubtitle",
    "shortjournal",
    "journaltitleaddon",
    "issuetitle",
    "issuesubtitle",
    "issuetitleaddon",
    "eventtitle",
    # proper-name fields
    "publisher",
    "origpublisher",
    "organization",
    "institution",
    "school",
    "series",
    "shortseries",
    "venue",
})


def _to_bibtexparser_v1(entry: dict[str, Any], *, indent: int) -> str:
    from bibtexparser import dumps  # ty: ignore[missing-module-member]
    from bibtexparser.bibdatabase import BibDatabase  # ty: ignore[import-not-found]
    from bibtexparser.bwriter import BibTexWriter  # ty: ignore[import-not-found]

    db = BibDatabase()
    db.entries = [entry]

    writer = BibTexWriter()
    writer.add_trailing_comma = True
    writer.indent = " " * indent

    return str(dumps(db, writer=writer).strip())


def _to_bibtexparser_v2(entry: dict[str, Any], *, indent: int) -> str:
    from bibtexparser import BibtexFormat, Library
    from bibtexparser.model import Entry, Field

    key = entry.pop("ID")
    entry_type = entry.pop("ENTRYTYPE")
    bibentry = Entry(
        entry_type=entry_type,
        key=key,
        fields=[
            Field(key=key, value=value, enclosing="{") for key, value in entry.items()
        ],
    )

    library = Library(blocks=[bibentry])
    bibfmt = BibtexFormat()
    bibfmt.indent = " " * indent
    bibfmt.trailing_comma = True

    from bibtexparser import write_string

    return write_string(library, bibtex_format=bibfmt).strip()


def _bibtex_protect_case(text: str) -> str:
    def protect(match: re.Match[str]) -> str:
        word = match.group()
        return f"{{{word}}}" if any(c.isupper() for c in word) else word

    return _CASE_WORD_RE.sub(protect, text)


def to_bibtex(
    document: Document,
    *,
    bibtex_unicode: bool | None = None,
    bibtex_journal_key: str | None = None,
    bibtex_export_file: bool | None = None,
    bibtex_protect_case: bool | None = None,
    indent: int = 2,
) -> str:
    """Convert a document to a BibTeX containing only valid metadata.

    To convert a document, it must have a valid BibTeX type
    (see :data:`~papis.bibtex.bibtex_types`) and a valid reference under the
    ``"ref"`` key (see :func:`~papis.bibtex.create_reference`). Valid BibTeX keys
    (see :data:`~papis.bibtex.bibtex_keys`) are exported, while other keys are
    ignored (see :data:`~papis.bibtex.bibtex_ignore_keys`) with the following rules:

    * :confval:`bibtex-unicode` is used to control whether the field values can
      contain unicode characters.
    * :confval:`bibtex-journal-key` is used to define the field name for the journal.
    * :confval:`bibtex-export-file` is used to also add a ``"file"`` field to
      the BibTeX entry, which can be used by e.g. Zotero to import documents.
    * :confval:`bibtex-protect-case` is used to control whether uppercase words
      are wrapped in braces to protect their case regardless of the BibTeX style.

    :param indent: set indentation for the BibTeX fields.
    :returns: a string containing the document metadata in a BibTeX format.
    """

    from papis.config import getboolean, getstring

    if bibtex_unicode is None:
        bibtex_unicode = getboolean("bibtex-unicode")

    if bibtex_journal_key is None:
        bibtex_journal_key = getstring("bibtex-journal-key")

    if bibtex_export_file is None:
        from papis.exceptions import DefaultSettingValueMissing

        try:
            # NOTE: this option is deprecated and should be removed in the future
            bibtex_export_file = getboolean("bibtex-export-zotero-file")
            logger.warning(
                "The 'bibtex-export-zotero-file' option is deprecated. "
                "Use 'bibtex-export-file' instead."
            )
        except DefaultSettingValueMissing:
            bibtex_export_file = getboolean("bibtex-export-file")

    if bibtex_protect_case is None:
        bibtex_protect_case = getboolean("bibtex-protect-case")

    from papis.bibtex import bibtex_type_converter, bibtex_types

    # determine bibtex type
    bibtex_type = ""
    if "type" in document:
        dtype = document["type"]

        if dtype in bibtex_types:
            bibtex_type = dtype
        elif dtype in bibtex_type_converter:
            bibtex_type = bibtex_type_converter[dtype]
        else:
            logger.error(
                "Invalid BibTeX type '%s' in document: '%s'.",
                dtype,
                document.get_info_file(),
            )
            return ""

    if not bibtex_type:
        bibtex_type = "article"

    from papis.bibtex import create_reference

    # determine ref value
    ref = create_reference(document)
    if not ref:
        logger.error("No valid ref found for document: '%s'.", document.get_info_file())

        return ""

    logger.debug("Using ref '%s'.", ref)

    # process keys
    entry = {
        "ID": ref,
        "ENTRYTYPE": bibtex_type,
    }

    from papis.bibtex import (
        author_list_to_author,
        bibtex_ignore_keys,
        bibtex_key_converter,
        bibtex_keys,
        bibtex_verbatim_fields,
        text_to_latex,
    )

    for key in sorted(document):
        bib_key = bibtex_key_converter.get(key, key)
        if bib_key not in bibtex_keys:
            continue

        if bib_key in bibtex_ignore_keys:
            continue

        bib_value = str(document[key])
        logger.debug("Processing BibTeX entry: '%s: %s'.", bib_key, bib_value)

        if bib_key == "journal":
            if bibtex_journal_key in document:
                bib_value = str(document[bibtex_journal_key])
            else:
                logger.warning(
                    "'journal-key' key '%s' is not present for ref '%s'.",
                    bibtex_journal_key,
                    document["ref"],
                )
        elif bib_key == "author" and "author_list" in document:
            bib_value = author_list_to_author(document, document["author_list"])

        override_key = f"{bib_key}_latex"
        if override_key in document:
            bib_value = str(document[override_key])
        elif bibtex_protect_case and bib_key in BIBTEX_PROTECT_CASE_FIELDS:
            bib_value = _bibtex_protect_case(bib_value)

        if not bibtex_unicode and bib_key not in bibtex_verbatim_fields:
            bib_value = text_to_latex(bib_value)
            bib_value = bib_value.replace(r"\{", "{").replace(r"\}", "}")

        entry[bib_key] = bib_value

    # handle file exporting
    if bibtex_export_file:
        files = document.get_files()
        if files:
            entry["file"] = ";".join(files)

    try:
        return _to_bibtexparser_v2(entry, indent=indent)
    except ImportError:
        return _to_bibtexparser_v1(entry, indent=indent)


def exporter(documents: list[Document]) -> str:
    """Convert documents into a list of BibLaTeX entries"""
    from papis.document import describe

    result = []
    for doc in documents:
        bib = to_bibtex(doc)
        if not bib:
            logger.warning("Skipping document export: '%s'.", describe(doc))
            continue

        result.append(bib)

    return "\n\n".join(result)
