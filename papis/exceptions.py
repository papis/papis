"""This module implements custom exceptions used to make the code more readable."""

from __future__ import annotations

import click


class UnexpectedSettingTypeError(ValueError):
    """Exception raised when a configuration setting has an unexpected type."""


class DefaultSettingValueMissing(KeyError):
    """Exception raised when a configuration setting is missing and has no
    default value."""

    def __init__(self, key: str) -> None:
        message = f"""

    The configuration setting '{key}' is not defined.
    Try setting its value in your configuration file as such:

        [settings]
        {key} = some-value

    Don't forget to check the documentation.
        """
        super().__init__(message)


class DocumentFolderNotFound(FileNotFoundError):
    """Exception raised when a document has no main folder."""

    def __init__(self, doc: str) -> None:
        from papis.strings import no_folder_attached_to_document

        super().__init__(f"{no_folder_attached_to_document}: '{doc}'")


class DuplicateDocumentError(RuntimeError):
    """Exception raised when a document is already in the library."""


class PickerError(click.ClickException):
    """Exception raised when a picker cannot be shown.

    This is different from a user not picking anything, which is not an error.
    If not handled, it makes the command exit with a non-zero exit code.
    """


class InvalidLibraryError(RuntimeError):
    """Exception raised when a library is found to be invalid or in an invalid state."""


class MissingLibraryDirectoryError(InvalidLibraryError):
    """Exception raised when a library does not have 'dir' set."""
