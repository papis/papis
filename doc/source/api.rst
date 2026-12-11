.. _api:

API
===

.. automodule:: papis.api
    :no-members:

Local operations
----------------

These functions operate exclusively on the client side without making any calls to the
API server.

.. autofunction:: pick_doc
.. autofunction:: pick
.. autofunction:: open_file
.. autofunction:: open_dir
.. autofunction:: edit_document
.. autofunction:: get_papis_id_from_folder
.. autofunction:: get_lib_name
.. autofunction:: set_lib_from_name

API operations
--------------

Thin wrappers around :class:`papis.client.Client`. Each corresponds to a server
endpoint. For more information, check out the Papis server API documentation.

Libraries
~~~~~~~~~

.. autofunction:: list_libraries
.. autofunction:: get_library_info
.. autofunction:: list_subfolders

Documents
~~~~~~~~~

.. autofunction:: get_documents
.. autofunction:: get_document
.. autofunction:: create_document
.. autofunction:: modify_document
.. autofunction:: delete_document
.. autodata:: IMMUTABLE_METADATA_FIELDS
.. autodata:: UNSET

``IMMUTABLE_METADATA_FIELDS`` lists the metadata keys that ``modify_document``
refuses to change. These fields should be managed through the file and notes endpoints.

``UNSET`` is the sentinel to indicate JSON ``null`` (keyword argument not provided) in
:func:`modify_document`.

Files
~~~~~

.. autofunction:: list_files
.. autofunction:: add_file
.. autofunction:: get_file
.. autofunction:: replace_file
.. autofunction:: delete_file
.. autofunction:: rename_file

Notes
~~~~~

.. autofunction:: get_notes
.. autofunction:: create_notes
.. autofunction:: replace_notes
.. autofunction:: delete_notes
.. autofunction:: rename_notes

Citations
~~~~~~~~~

.. autofunction:: get_citations
.. autofunction:: fetch_citations
.. autofunction:: delete_citations
.. autofunction:: get_cited_by
.. autofunction:: fetch_cited_by
.. autofunction:: delete_cited_by

Exporters
~~~~~~~~~

.. autofunction:: list_export_formats
.. autofunction:: export_documents

Sources
~~~~~~~

.. autofunction:: list_sources
.. autofunction:: lookup_document
.. autofunction:: search_sources
.. autofunction:: parse_content

Doctor
~~~~~~

.. autofunction:: list_doctor_checks
.. autofunction:: run_doctor

Config
~~~~~~

.. autofunction:: get_config

Cache
~~~~~

.. autofunction:: clear_cache

Capabilities
~~~~~~~~~~~~

.. autofunction:: has_filesystem_access

Health
~~~~~~

.. autofunction:: get_health

API client convenience functions
--------------------------------

These build on top of the API client functions.

.. autofunction:: edit_notes
.. autofunction:: get_config_value
.. autofunction:: find_duplicate
.. autofunction:: documents_to_query
.. autofunction:: has_filesystem_access

