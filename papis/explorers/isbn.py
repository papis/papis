from __future__ import annotations

import click

import papis.logging
from papis.exceptions import SourceQueryError
from papis.explorers import as_explorer
from papis.isbn import ISBN_SERVICE_NAMES, get_data

logger = papis.logging.get_logger(__name__)


@as_explorer("isbn")
@click.option("--query", "-q", default=None)
@click.option(
    "--service",
    "-s",
    default=ISBN_SERVICE_NAMES[0],
    type=click.Choice(ISBN_SERVICE_NAMES),
)
def cli(ctx: click.core.Context, query: str, service: str) -> None:
    """
    Look for documents online by ISBN.

    For example, to look for a document with the author "Albert Einstein" and
    open it with Firefox, you can call:

    .. code:: sh

        papis explore \\
            isbn -q 'Albert einstein' \\
            pick \\
            cmd 'firefox {doc[url]}'
    """
    if not query:
        logger.warning("No query provided.")
        return None

    logger.info("Looking up ISBN documents...")

    from papis.document import from_data

    try:
        data = get_data(query=query, service=service)
    except SourceQueryError as exc:
        logger.error("%s", exc)
        return

    docs = [from_data(data=d) for d in data]
    ctx.obj["documents"] += docs

    logger.info("Found %d documents.", len(docs))
