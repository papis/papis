"""Server-side git helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import papis.config
import papis.logging
from papis import git as _git
from papis.git import GitError
from papis.server.exceptions import ErrorCode, PreconditionFailedError

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from papis.paths import PathLike


logger = papis.logging.get_logger(__name__)


is_repo = _git.is_repo


def commit(path: PathLike, message: str) -> None:
    """Commit staged changes.

    :param path: a folder with a git repository.
    :param message: a commit message.
    """
    try:
        _git.commit(path, message)
    except GitError as exc:
        logger.error("%s", exc)


def rm_cached(
    path: PathLike,
    resources: PathLike | Sequence[PathLike],
    *,
    recursive: bool = False,
) -> None:
    """Remove *resources* from index.

    :param path: a folder with a git repository.
    :param resources: a resource (or sequence of resources) to remove.
    :param recursive: if *True*, remove the resources recursively.
    """
    try:
        _git.rm_cached(path, resources, recursive=recursive)
    except GitError as exc:
        logger.error("%s", exc)


def add_and_commit(
    path: PathLike,
    resources: PathLike | Sequence[PathLike],
    message: str,
) -> None:
    """Stage *resources* and commit.

    :param path: a folder with a git repository.
    :param resources: a resource (or sequence of resources) to add.
    :param message: a commit message.
    """
    try:
        _git.add_and_commit(path, resources, message)
    except GitError as exc:
        logger.error("%s", exc)


def should_use_git(git: bool | None, path: Path | str, *, root: Path | str) -> bool:
    """Resolve ``?git`` + ``use-git`` config, raise 412 if no repo.

    :param git: explicit override (``?git=true``/``?git=false``) or ``None``.
    :param path: directory to verify is inside a git repo.
    :param root: the library root; the repo check will not walk above this directory.
    :return: ``True`` if git operations should proceed, ``False`` otherwise.
    :raises PreconditionFailedError: when git is enabled but *path* isn't in a git repo.
    """
    if git is not None:
        do_use_git = git
    else:
        do_use_git = papis.config.getboolean("use-git") or False

    if do_use_git and not _git.is_repo(path, root=str(root)):
        raise PreconditionFailedError(
            "Git is enabled but the library is not a git repository. "
            "Run 'papis init' or 'git init' on the server.",
            type=ErrorCode.NOT_A_GIT_REPOSITORY,
        )

    return do_use_git
