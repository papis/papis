from __future__ import annotations

import os
import sys
from typing import Any

from papis.strings import FormatPattern


def _f(value: str) -> FormatPattern:
    return FormatPattern("python", value)


def get_default_opener() -> str:
    """Get the default file opener for the current system
    """
    if sys.platform.startswith("darwin"):
        return "open"
    elif sys.platform == "win32":
        # NOTE: 'start' is a cmd internal command and cannot be called on its
        # own without 'call(..., shell=True)' so this calls 'cmd.exe' directly
        return "cmd.exe /c start"
    else:
        # NOTE: should work on Linux / FreeBSD / cygwin
        return "xdg-open"

# NOTE: Try to keep these in the same order as in the `default_settings.rst`
# document in the docs, so they can be easily checked and updated


NOT_SET = object()

settings: dict[str, Any] = {
    # unused or deprecated
    "add-interactive": False,
    "mvtool": "mv",
    "formater": NOT_SET,  # spell: disable
    "doctor-keys-exist-keys": NOT_SET,
    "doctor-key-type-check-keys": NOT_SET,
    "doctor-key-type-check-separator": NOT_SET,
    "doctor-key-type-keys": NOT_SET,
    "doctor-key-type-keys-extend": NOT_SET,
    "doctor-key-type-separator": NOT_SET,

    # general settings
    "local-config-file": ".papis.config",
    "dir-umask": 0o755,
    "use-git": False,
    "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_9_3)",
    "scripts-short-help-regex": ".*papis-short-help: *(.*)",
    "info-name": "info.yaml",
    "doc-url-key-name": "doc_url",
    "default-library": "papers",
    "format-doc-name": "doc",
    "match-format": _f(
        "{doc[tags]}{doc.subfolder}{doc[title]}{doc[author]}{doc[year]}{doc[ref]}"),
    "header-format": _f(
        "<ansired>{doc.html_escape[title]}</ansired>\n"
        " <ansigreen>{doc.html_escape[author]}</ansigreen>\n"
        "  <ansiblue>({doc.html_escape[year]})</ansiblue> "
        "[<ansiyellow>{doc.html_escape[tags]}</ansiyellow>]"
    ),
    "header-format-file": None,
    "info-allow-unicode": True,
    "unique-document-keys": ["doi", "isbn", "isbn10", "eprint", "url", "doc_url"],
    "document-description-format": _f("{doc[title]} - {doc[author]}"),
    "sort-field": None,
    "sort-reverse": False,
    "formatter": "python",
    "doc-paths-lowercase": True,
    "doc-paths-extra-chars": "",
    "doc-paths-word-separator": "-",
    "ref-word-separator": "_",
    "library-header-format": _f(
        "<ansired>{library[name]}</ansired>"
        " <ansiblue>{library[dir]}</ansiblue>"
    ),
    "document-field-types": [
        "abstract:str",
        "author:str",
        "author_list:list",
        "doi:str",
        "files:list",
        "isbn:str",
        "journal:str",
        "month:int",
        "note:str",
        "notes:str",
        "publisher:str",
        "ref:str",
        "shorttitle:str",
        "tags:list",
        "title:str",
        "type:str",
        "year:int",
    ],
    "document-field-types-extend": [],

    # shell completions
    "prefix-only-completions": False,
    "completion-format": _f("{doc[ref]}"),
    "completion-help-format": _f("{doc[title]} - {doc[author]}"),

    # tools
    "opentool": get_default_opener(),
    "browser": os.environ.get("BROWSER") or get_default_opener(),
    "picktool": "papis",
    "editor": (
        os.environ.get("EDITOR")
        or os.environ.get("VISUAL")
        or get_default_opener()),
    "file-browser": get_default_opener(),

    # bibtex
    "bibtex-journal-key": "journal",
    "extra-bibtex-keys": [],
    "bibtex-ignore-keys": [],
    "extra-bibtex-types": [],
    "bibtex-unicode": False,
    "bibtex-export-file": False,
    "bibtex-protect-case": False,
    "multiple-authors-separator": " and ",
    "multiple-authors-format": _f("{au[family]}, {au[given]}"),

    # csl
    "csl-style": "harvard1",
    "csl-formatter": "plain",

    # csv
    "exporter-csv-keys": [],
    "exporter-csv-keys-extend": [],
    "exporter-csv-delimiter": ",",
    "exporter-csv-dialect": "excel",

    # add
    "ref-format": _f("{doc[title]:.15} {doc[author]:.6} {doc[year]}"),
    "add-folder-name": _f(""),
    "add-file-name": _f(""),
    "add-subfolder": "",
    "add-confirm": False,
    "add-edit": False,
    "add-open": False,
    "add-download-files": True,
    "add-fetch-citations": False,
    "auto-doctor": False,
    "time-stamp": True,

    # browse
    "browse-key": "auto",
    "browse-query-format": _f("{doc[title]} {doc[author]}"),
    "search-engine": "https://duckduckgo.com",

    # edit
    "notes-name": _f("notes.tex"),
    "notes-template": "",

    # doctor
    "doctor-default-checks": ["files", "biblatex-required-keys", "bibtex-type", "refs",
                              "empty-fields"],
    "doctor-default-checks-extend": [],
    "doctor-keys-missing-keys": ["title", "author", "author_list", "ref"],
    "doctor-keys-missing-keys-extend": [],
    "doctor-duplicated-keys-keys": ["ref"],
    "doctor-duplicated-keys-keys-extend": [],
    "doctor-duplicated-values-keys": ["files", "author_list"],
    "doctor-duplicated-values-keys-extend": [],
    "doctor-html-codes-keys": ["title", "author", "abstract", "journal"],
    "doctor-html-codes-keys-extend": [],
    "doctor-html-tags-keys": ["title", "author", "abstract", "journal"],
    "doctor-html-tags-keys-extend": [],
    "doctor-field-type-separator": None,

    # open
    "open-mark": False,
    "mark-key-name": "marks",
    "mark-format-name": "mark",
    "mark-header-format": _f("{mark[name]} - {mark[value]}"),
    "mark-match-format": _f("{mark[name]} - {mark[value]}"),
    "mark-opener-format": get_default_opener(),

    # serve
    "serve-empty-query-get-all-documents": False,
    "serve-default-tag-sorting": "numeric",
    "serve-timeline-max": 500,
    "serve-enable-timeline": False,
    # serve-frameworks
    "serve-user-css": [],
    "serve-user-js": [],
    "serve-font-awesome-css": [("https://cdnjs.cloudflare.com/ajax/"
                               "libs/font-awesome/6.2.1/css/all.min.css"),
                               ("https://cdnjs.cloudflare.com/ajax/"
                                "libs/font-awesome/6.2.1/css/brands.min.css"),
                               ("https://cdnjs.cloudflare.com/ajax/"
                                "libs/font-awesome/6.2.1/css/solid.min.css"),
                               ],
    "serve-bootstrap-css": ("https://cdn.jsdelivr.net/npm/"
                            "bootstrap@5.1.1/dist/css/bootstrap.min.css"),
    "serve-bootstrap-js": ("https://cdn.jsdelivr.net/npm/"
                           "bootstrap@5.1.1/dist/js/bootstrap.bundle.min.js"),
    "serve-jquery-js": "https://code.jquery.com/jquery-3.6.0.min.js",
    "serve-jquery.dataTables-css": ("https://cdn.datatables.net/"
                                    "v/bs5/dt-1.13.1/kt-2.8.0/"
                                    "sc-2.0.7/sb-1.4.0/datatables.min.css"),
    "serve-jquery.dataTables-js": ("https://cdn.datatables.net/"
                                   "v/bs5/dt-1.13.1/kt-2.8.0/"
                                   "sc-2.0.7/sb-1.4.0/datatables.min.js"),
    "serve-katex-css": ("https://cdn.jsdelivr.net/npm/"
                        "katex@0.16.4/dist/katex.min.css"),
    "serve-katex-js": ("https://cdn.jsdelivr.net/npm/"
                       "katex@0.16.4/dist/katex.min.js"),
    "serve-katex-auto-render-js":
    ("https://cdn.jsdelivr.net/npm/"
     "katex@0.16.4/dist/contrib/auto-render.min.js"),
    "serve-ace-urls": [("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/ace.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/mode-yaml.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/mode-bibtex.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/mode-markdown.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/mode-latex.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/ext-textarea.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/ext-settings_menu.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/ext-keybinding_menu.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/keybinding-vim.min.js"),
                       ("https://cdnjs.cloudflare.com/ajax/libs/ace/"
                        "1.14.0/keybinding-emacs.min.js"),
                       ],
    "serve-timeline-js": ("https://cdn.knightlab.com/libs/timeline3/"
                          "latest/js/timeline.js"),
    "serve-timeline-css": ("https://cdn.knightlab.com/libs/timeline3/"
                           "latest/css/timeline.css"),

    # server
    "server-local-mode": True,
    "server-max-page-size": 0,
    "server-url": "http://127.0.0.1:8383",
    "server-background": False,
    "server-log-file": "",
    "server-fs-watcher-enabled": False,
    "server-fs-watcher-debounce": 0.25,
    "server-fs-watcher-batch-interval": 0.5,
    "server-request-timeout": 120,

    # citations
    "citations-file-name": "citations.yaml",
    "cited-by-file-name": "cited-by.yaml",

    # downloaders
    "downloader-proxy": None,
    "isbn-service": "openl",

    # database
    "default-query-string": ".",
    "database-backend": "papis",
    "use-cache": True,
    "cache-dir": None,

    "whoosh-schema-fields": ["doi"],
    "whoosh-schema-prototype":
    "{\n"
    '"author": TEXT(stored=True),\n'
    '"title": TEXT(stored=True),\n'
    '"year": TEXT(stored=True),\n'
    '"tags": TEXT(stored=True),\n'
    "}",

    "sqlite-schema-fields": [
        "author",
        "doi",
        "journal",
        "ref",
        "tags",
        "title",
        "type",
        "year",
        # NOTE: this is mainly here for a 'test_rename_no_matching_documents'
        "url",
    ],
    "sqlite-schema-fields-extend": [],

    # fzf options
    "fzf-binary": "fzf",
    "fzf-extra-flags": ["--ansi", "--multi", "-i"],
    "fzf-extra-bindings": ["ctrl-s:jump"],
    "fzf-header-format": _f(
        "{c.Fore.MAGENTA}{doc[title]:<70.70}{c.Style.RESET_ALL}"
        " :: "
        "{c.Fore.CYAN}{doc[author]:<20.20}{c.Style.RESET_ALL}"
        "{c.Fore.YELLOW}«{doc[year]:4}»{c.Style.RESET_ALL}:{doc[tags]}"),
}
