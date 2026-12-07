from __future__ import annotations

import collections
import json
import os
import tempfile
from typing import TYPE_CHECKING, Any

import click
from flask import Flask, Response, redirect, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.routing import BaseConverter

import papis.cli
import papis.config
import papis.logging

if TYPE_CHECKING:
    from papis.document import Document

logger = papis.logging.get_logger(__name__)

USE_GIT = False
TAGS_LIST: dict[str, dict[str, int] | None] = {}


def _json(data: Any, status: int = 200) -> Response:
    return Response(json.dumps(data), status=status, mimetype="application/json")


def page_query(libname: str, query: str) -> Response:
    _handle_lib(libname)

    from papis.api import get_documents_in_lib
    docs = get_documents_in_lib(libname, query)
    return page_main(libname, docs, query)


def page_serve_all(libname: str) -> Response:
    _handle_lib(libname)

    from papis.api import get_all_documents_in_lib
    docs = get_all_documents_in_lib(libname)
    return page_main(libname, docs, "All documents")


def page_main(libname: str | None = None,
              docs: list[Document] | None = None,
              query: str | None = None) -> Response:
    from papis.web.search import QUERY_PLACEHOLDER, html

    if docs is None:
        docs = []

    from papis.api import get_all_documents_in_lib, get_lib_name
    libname = libname or get_lib_name()
    _handle_lib(libname)

    if len(docs) == 0:
        if papis.config.getboolean("serve-empty-query-get-all-documents"):
            docs = get_all_documents_in_lib(libname)

    libfolder = papis.config.get_lib_from_name(libname).path
    placeholder = QUERY_PLACEHOLDER
    page = html(documents=docs,
                libname=libname,
                libfolder=libfolder,
                pretitle=query or "HOME",
                query=query or placeholder)
    return Response(str(page), mimetype="text/html")


def clear_cache(libname: str) -> Response:
    _handle_lib(libname)

    from papis.database import get_database
    db = get_database(libname)
    db.clear()
    db.initialize()
    return redirect("/library", code=301)


def page_tags(libname: str | None = None,
              sort_by: str | None = None) -> Response:
    from papis.api import get_all_documents_in_lib, get_lib_name
    libname = libname or get_lib_name()
    _handle_lib(libname)
    docs = get_all_documents_in_lib(libname)

    from papis.web.tags import ensure_tags_list, html
    tags_of_tags = [tag
                    for d in docs
                    for tag in ensure_tags_list(d["tags"])]
    if TAGS_LIST.get(libname) is None:
        lib_tags = collections.defaultdict(int)
        for tag in tags_of_tags:
            lib_tags[tag] += 1
        TAGS_LIST[libname] = lib_tags

    page = html(libname=libname,
                pretitle="TAGS",
                tags=TAGS_LIST[libname] or {},
                sort_by=sort_by or "")

    return Response(str(page), mimetype="text/html")


def page_tags_refresh(libname: str | None = None) -> Response:
    from papis.api import get_lib_name
    libname = libname or get_lib_name()

    _handle_lib(libname)
    TAGS_LIST[libname] = None
    return redirect(f"/library/{libname}/tags", code=301)


def page_libraries() -> Response:
    from papis.api import get_lib_name
    libname = get_lib_name()

    from papis.web.libraries import html
    page = html(libname=libname)
    return Response(str(page), mimetype="text/html")


def page_document(libname: str, papis_id: str) -> Response:
    from papis.web.docview import html

    doc = _get_document(libname, papis_id)
    page = html(libname=libname, doc=doc)
    return Response(str(page), mimetype="text/html")


def fetch_citations(libname: str, papis_id: str) -> Response:
    doc = _get_document(libname, papis_id)

    from papis.citations import fetch_and_save_citations
    fetch_and_save_citations(doc)
    return _redirect_back()


def fetch_cited_by(libname: str, papis_id: str) -> Response:
    doc = _get_document(libname, papis_id)

    from papis.citations import fetch_and_save_cited_by_from_database
    fetch_and_save_cited_by_from_database(doc)
    return _redirect_back()


def get_libraries() -> Response:
    logger.info("Getting libraries.")

    from papis.api import get_libraries
    libs = get_libraries()
    logger.debug("Found libraries: '%s'.", "', '".join(libs))

    return _json(libs)


def get_library(libname: str) -> Response:
    logger.info("Getting library '%s'.", libname)
    lib = papis.config.get_lib_from_name(libname)

    return _json({"name": lib.name, "path": lib.path})


def get_all_documents(libname: str) -> Response:
    _handle_lib(libname)

    from papis.api import get_all_documents_in_lib
    docs = get_all_documents_in_lib(libname)
    return serve_documents(docs)


def get_query(libname: str, query: str) -> Response:
    _handle_lib(libname)
    logger.info("Querying in library '%s' for '%s'.", libname, query)

    from papis.api import get_documents_in_lib
    docs = get_documents_in_lib(libname, query)
    return serve_documents(docs)


def serve_documents(docs: list[Document]) -> Response:
    """
    Serve a list of documents and set the files attribute to
    the full paths so that the user can reach them.
    """
    logger.info("Serving %s documents.", len(docs))

    # get absolute paths for files
    for d in docs:
        d["files"] = d.get_files()

    return _json(docs)


def _redirect_back() -> Response:
    return redirect(request.headers.get("Referer", "/library"), code=301)


def get_document_format(libname: str, query: str, fmt: str) -> Response:
    from papis.api import get_documents_in_lib
    docs = get_documents_in_lib(libname, query)

    from papis.commands.export import run as export
    fmts = export(docs, fmt)

    return _json(fmts)


def send_local_document_file(libname: str, localpath: str) -> Response:
    libfolder = papis.config.get_lib_from_name(libname).path
    from werkzeug.exceptions import NotFound

    try:
        return send_from_directory(os.path.abspath(libfolder), localpath,
                                   mimetype="application/pdf")
    except NotFound as e:
        raise FileNotFoundError(f"File '{localpath}' does not exist") from e


def _handle_lib(libname: str) -> None:
    from papis.api import set_lib_from_name
    set_lib_from_name(libname)


def _get_document(libname: str, papis_id: str) -> Document:
    _handle_lib(libname)

    from papis.database import get_database
    db = get_database(libname)
    doc = db.find_by_id(papis_id)
    if not doc:
        raise ValueError(
            f"Document with ref '{papis_id}' not found in the database"
            )
    return doc


def update_notes(libname: str, papis_id: str) -> Response:
    doc = _get_document(libname, papis_id)
    form = request.form
    new_notes = form["value"]

    from papis.notes import notes_path
    path = notes_path(doc)

    with open(path, "w+", encoding="utf-8") as fdr:
        fdr.write(new_notes)
    return _redirect_back()


def update_info(libname: str, papis_id: str) -> Response:
    """
    It updates the information by the provided form.

    It first checks that the yaml is readable by using
    yaml_to_data function. If it is successful it supposes
    it is a correct yaml, it overwrites the old yaml
    and updates the database and the document with it.
    """
    doc = _get_document(libname, papis_id)
    form = request.form
    new_info = form["value"]
    info_path = doc.get_info_file()

    logger.info("Checking syntax of the info file: '%s'.", info_path)
    with tempfile.NamedTemporaryFile(
            mode="w+", delete=False, encoding="utf-8"
            ) as fdr:
        fdr.write(new_info)

    from papis.yaml import yaml_to_data
    try:
        yaml_to_data(fdr.name, raise_exception=True)
    except ValueError as e:
        os.unlink(fdr.name)
        return _json({"message": f"Error in info file: {e}"}, 404)
    else:
        os.unlink(fdr.name)

        logger.info("Info file is valid.")
        with open(info_path, "w+", encoding="utf-8") as fd:
            fd.write(new_info)

        doc.load()

        from papis.api import save_doc
        save_doc(doc)

        return _redirect_back()


def update_page_document(libname: str, papis_id: str) -> Response:
    doc = _get_document(libname, papis_id)
    form = request.form

    result = {}
    for key in form:
        if key == "newkey-name":
            newkey = form["newkey-name"]
            if newkey:
                result[newkey] = form.get("newkey-value", "")
        elif key == "newkey-value":
            pass
        else:
            result[key] = form[key]

    from papis.commands.update import run as update
    update(document=doc, data=result, git=USE_GIT)
    return _redirect_back()


def serve_static(static_path: str) -> Response:
    from papis.web.static import static_paths
    from werkzeug.exceptions import NotFound

    for folder in static_paths():
        try:
            return send_from_directory(os.path.abspath(folder), static_path)
        except NotFound:
            continue
    raise FileNotFoundError(f"File '{static_path}' does not exist")


class PapisIdConverter(BaseConverter):
    regex = "[a-z0-9]+"


def create_app() -> Flask:
    app = Flask(__name__, static_folder=None)
    app.url_map.converters["papis_id"] = PapisIdConverter

    @app.errorhandler(Exception)
    def handle_error(error: Exception) -> Response:
        if isinstance(error, HTTPException):
            if error.code == 404:
                path = request.full_path.rstrip("?")
                return _json({"message": f"Server path {path} not understood"}, 404)
            return _json({"message": error.description}, error.code or 400)
        return _json({"message": str(error)}, 400)

    @app.get("/")
    def home() -> Response:
        return redirect("/library", code=301)

    @app.get("/library/<libname>/query")
    def query_page(libname: str) -> Response:
        return page_query(libname, request.args.get("q", ""))

    @app.get("/library/<libname>/tags")
    def tags_page(libname: str) -> Response:
        return page_tags(libname, request.args.get("sort"))

    app.add_url_rule("/library", view_func=page_main, strict_slashes=False)
    app.add_url_rule("/library/<libname>", view_func=page_main)
    app.add_url_rule("/libraries", view_func=page_libraries)
    app.add_url_rule("/library/<libname>/all", view_func=page_serve_all)
    app.add_url_rule("/library/<libname>/document/<papis_id:papis_id>",
                     view_func=page_document)
    app.add_url_rule("/library/<libname>/tags/refresh", view_func=page_tags_refresh)
    app.add_url_rule("/library/<libname>/file/<path:localpath>",
                     view_func=send_local_document_file)
    app.add_url_rule("/library/<libname>/clear_cache", view_func=clear_cache)
    app.add_url_rule("/static/<path:static_path>", view_func=serve_static)
    app.add_url_rule("/api/library", view_func=get_libraries)
    app.add_url_rule("/api/library/<libname>", view_func=get_library)
    app.add_url_rule("/api/library/<libname>/document", view_func=get_all_documents)
    app.add_url_rule("/api/library/<libname>/document/<path:query>", view_func=get_query)
    app.add_url_rule("/api/library/<libname>/document/<path:query>/format/<fmt>",
                     view_func=get_document_format)

    for suffix, view in (
        ("", update_page_document),
        ("notes/", update_notes),
        ("info/", update_info),
        ("fetch-citations/", fetch_citations),
        ("fetch-cited-by/", fetch_cited_by),
    ):
        app.add_url_rule(
            f"/library/<libname>/document/{suffix}<papis_id:papis_id>",
            view_func=view, methods=["POST"],
        )

    return app


@click.command("serve")
@click.help_option("-h", "--help")
@click.option("-p", "--port",
              help="Port to listen to",
              default=8888, type=int)
@papis.cli.git_option(help="Add changes made to the info file")
@click.option("--address",
              "--host",
              help="Address to bind",
              default="localhost")
def cli(address: str, port: int, git: bool) -> None:
    """
    Start a papis server
    """
    global USE_GIT
    USE_GIT = git

    from papis.web.pdfjs import detect_pdfjs, error_message

    if not detect_pdfjs():
        logger.warning(error_message())

    logger.info("Starting server in address 'http://%s:%s'.",
                address or "localhost",
                port)
    logger.info("Press <Ctrl-C> to exit.")
    logger.info("THIS COMMAND IS EXPERIMENTAL, expect bugs. Feedback appreciated!")

    # Enable concurrent request handling.
    create_app().run(host=address, port=port, threaded=True, use_reloader=False)
