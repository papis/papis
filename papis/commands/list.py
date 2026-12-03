"""
This command is used to list items in a library.

Examples
^^^^^^^^

- List all files associated will all documents in the library:

    .. code:: sh

        papis list --all --file

- List the year and title of all documents with some custom formatting:

    .. code:: sh

        papis list --all --format '{doc[year]} {doc[title]}'

- List all documents according to the ``bibitem`` formatting (stored in a template
  file ``bibitem.template``):

    .. code:: sh

        papis list --all --template bibitem.template

- For scripting, printing the id of a series of documents is valuable in order
  to further use the id in other scripts:

    .. code:: sh

        papis_id=$(papis list --id einstein)
        papis open papis_id:${papis_id}
        papis edit papis_id:${papis_id}
        # etc.

- List various plugins and extensions that Papis sees:

    .. code:: sh

        papis list --libraries
        papis list --sources
        papis list --exporters
        papis list --doctors

Command-line interface
^^^^^^^^^^^^^^^^^^^^^^

.. click:: papis.commands.list:cli
    :prog: papis list
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

import click

import papis.cli
import papis.config
import papis.logging

if TYPE_CHECKING:
    from collections.abc import Sequence

    from papis.document import Document
    from papis.strings import AnyString

logger = papis.logging.get_logger(__name__)


def list_plugins(show_paths: bool = False,
                 show_libraries: bool = False,
                 show_exporters: bool = False,
                 show_sources: bool = False,
                 show_pickers: bool = False,
                 show_doctor: bool = False,
                 verbose: bool = False) -> list[str]:
    import colorama as c

    from papis.commands import make_short_help
    from papis.plugin import get_entrypoints

    def _format(name: str, ids: str) -> str:
        return (f"{c.Style.BRIGHT}{name}{c.Style.RESET_ALL}"
                f" {c.Fore.YELLOW}{ids}{c.Style.RESET_ALL}")

    def _stringify(namespace: str) -> list[str]:
        results = []
        for ep in get_entrypoints(namespace):
            results.append(_format(ep.name, f"{ep.module}.{ep.attr}"))
            try:
                p = ep.load()
            except Exception as exc:
                logger.error("Failed to load '%s' plugin from namespace '%s'.",
                             ep.name, namespace, exc_info=exc)
                continue

            if verbose and p.__doc__:
                descr = make_short_help(p.__doc__, "No description available.")
                results.append(f"    {descr}")

        return results

    if show_paths:
        return [
            _format("PAPIS_CONFIG_HOME", papis.config.get_config_home()),
            _format("PAPIS_CONFIG_FOLDER", papis.config.get_config_folder()),
            _format("PAPIS_CONFIG_FILE", papis.config.get_config_file()),
            _format("PAPIS_CONFIG_PY_FILE", papis.config.get_configpy_file()),
            _format("PAPIS_SCRIPTS_FOLDER", papis.config.get_scripts_folder()),
        ]

    if show_libraries:
        return [
            _format(lib, papis.config.getstring("dir", section=lib))
            for lib in papis.config.get_libs()
        ]

    if show_doctor:
        from papis.doctor import REGISTERED_CHECKS
        results = []
        for name, check in REGISTERED_CHECKS.items():
            # NOTE: not all Callables have a __name__, so we guard against it
            func_name = getattr(check.operate, "__name__", "operate")
            results.append(
                _format(name, f"{check.operate.__module__}.{func_name}")
            )
            if verbose and check.operate.__doc__ is not None:
                descr = make_short_help(check.operate.__doc__,
                                        "No description available.")
                results.append(f"    {descr}")

        return results

    if show_exporters:
        from papis.exporters import EXPORTER_NAMESPACE_NAME
        return _stringify(EXPORTER_NAMESPACE_NAME)

    if show_sources:
        from papis.sources.client import get_known_sources

        results = []
        for handler in get_known_sources():
            capabilities = []
            if "lookup" in handler.capabilities:
                capabilities.append("lookup")
            if "search" in handler.capabilities:
                fields = ["free-text", *handler.search_fields]
                capabilities.append(f"search ({', '.join(fields)})")
            if "parse" in handler.capabilities:
                capabilities.append("parse")

            ids = f"{handler.__module__}.{handler.__name__}"
            results.append(_format(handler.name, ids))

            if verbose and handler.__doc__:
                descr = make_short_help(handler.__doc__, "No description available.")
                results.append(f"    {descr}")

            results.append(f"    Capabilities: {', '.join(capabilities)}.")

        return results

    if show_pickers:
        from papis.pick import PICKER_NAMESPACE_NAME
        return _stringify(PICKER_NAMESPACE_NAME)

    return []


def list_documents(documents: Sequence[Document],
                   show_files: bool = False,
                   show_dir: bool = False,
                   show_id: bool = False,
                   show_info: bool = False,
                   show_notes: bool = False,
                   show_format: AnyString = "",
                   template: str | None = None
                   ) -> list[str]:
    """List document properties.

    :arg template: a path to a file containing a format pattern that can be
        used instead of *show_format*.
    :return: a list of properties depending on the given flags.
    """

    if show_files:
        return [f for doc in documents for f in doc.get_files()]

    if show_id:
        from papis.id import get as get_id
        return [get_id(d) for d in documents]

    if show_notes:
        return [f for doc in documents for f in doc.get_notes()]

    if show_info:
        return [d.get_info_file() for d in documents]

    if show_format or template is not None:
        if not show_format and template is not None:
            if not os.path.exists(template):
                logger.error("Template file '%s' not found.", template)
                return []

            with open(template, encoding="utf-8") as fd:
                show_format = fd.read()

        from papis.document import describe
        from papis.format import format

        return [
            format(show_format, document, default=describe(document))
            for document in documents
        ]

    return [f for d in documents if (f := d.get_main_folder()) is not None]


run = list_documents


@click.command("list")
@click.help_option("--help", "-h")
@papis.cli.query_argument()
@papis.cli.bool_flag(
    "-i", "--info", "show_info",
    help="Show the info file for each document.")
@papis.cli.bool_flag(
    "--id", "show_id",
    help="Show the papis id for each document.")
@papis.cli.bool_flag(
    "-f", "--file", "show_files",
    help="Show the files for each document.")
@papis.cli.bool_flag(
    "-d", "--dir", "show_dir",
    help="Show the folder name containing each document.")
@papis.cli.bool_flag(
    "-n", "--notes", "show_notes",
    help="Show notes files for each document.")
@click.option(
    "--format", "show_format",
    help="Show documents using a custom format, e.g. '{doc[year]} {doc[title]}'.",
    type=papis.cli.FormatPatternParamType(),
    default="")
@papis.cli.bool_flag(
    "--paths", "show_paths",
    help="List configuration paths used by Papis.")
@papis.cli.bool_flag(
    "--libraries", "show_libraries",
    help="List defined libraries.")
@papis.cli.bool_flag(
    "--exporters", "show_exporters",
    help="List available exporters.")
@papis.cli.bool_flag(
    "--sources", "show_sources",
    help="List available sources.")
@papis.cli.bool_flag(
    "--pickers", "show_pickers",
    help="List available pickers.")
@papis.cli.bool_flag(
    "--doctors", "show_doctor",
    help="List available doctor checks.")
@click.option(
    "--template",
    help="Template file containing a papis format to list documents.",
    type=click.Path(exists=True, dir_okay=False),
    default=None)
@papis.cli.bool_flag(
    "--quiet",
    help="Do not show short descriptions for plugins (exporters, etc.).",
    default=False)
@papis.cli.all_option()
@papis.cli.sort_option()
@papis.cli.doc_folder_option()
def cli(query: str,
        show_info: bool,
        show_id: bool,
        show_files: bool,
        show_notes: bool,
        show_dir: bool,
        show_format: str,
        show_paths: bool,
        show_libraries: bool,
        show_exporters: bool,
        show_sources: bool,
        show_pickers: bool,
        show_doctor: bool,
        template: str | None,
        quiet: bool,
        _all: bool,
        doc_folder: tuple[str, ...],
        sort_field: str | None,
        sort_reverse: bool) -> None:
    """List document metadata."""

    objects = list_plugins(
        show_paths=show_paths,
        show_libraries=show_libraries,
        show_exporters=show_exporters,
        show_sources=show_sources,
        show_pickers=show_pickers,
        show_doctor=show_doctor,
        verbose=not quiet)

    for o in objects:
        click.echo(o)

    if objects:
        return

    documents = papis.cli.handle_doc_folder_query_all_sort(
        query, doc_folder, sort_field, sort_reverse, _all)

    if not documents:
        from papis.strings import no_documents_retrieved_message
        logger.warning(no_documents_retrieved_message)
        return

    objects = run(
        documents,
        show_notes=show_notes,
        show_files=show_files,
        show_dir=show_dir,
        show_id=show_id,
        show_info=show_info,
        show_format=show_format,
        template=template)

    for o in objects:
        click.echo(o)
