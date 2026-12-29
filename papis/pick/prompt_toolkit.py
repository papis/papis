from __future__ import annotations

import sys
from typing import TYPE_CHECKING, TypeVar

from papis.pick import Picker

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

T = TypeVar("T")


class PromptToolkitPicker(Picker[T]):
    """A picker that uses ``prompt_toolkit`` as a backend."""

    def __call__(
        self,
        items: Sequence[T],
        header_filter: Callable[[T], str] = str,
        match_filter: Callable[[T], str] = str,
        default_index: int = 0,
    ) -> list[T]:
        from papis.tui.picker import PickerApplication

        if len(items) == 0:
            return []

        if len(items) == 1:
            return [items[0]]

        from papis.exceptions import PickerError

        def run() -> list[T]:
            picker = PickerApplication(
                items, default_index, header_filter, match_filter
            )
            try:
                picker.run()
            except EOFError as exc:
                # NOTE: this happens when 'stdin' runs out before the user picks
                # anything, e.g. when it is redirected from '/dev/null'.
                raise PickerError(
                    "Cannot show the picker when no interactive input is available."
                ) from exc

            return picker.options_list.get_selection()

        # NOTE: prompt_toolkit works in interactive mode, so when we call it
        # from something that is not a full terminal (e.g. in a pipe, redirect,
        # variable assignment a=$(papis ...)), it will hang waiting for input.
        #
        # This works around that by setting stdout to stderr when not isatty so
        # that prompt_toolkit writes to stderr and we can capture stdout and pipe it.
        #
        # WARN: This still won't work when stderr is redirected as well, e.g.
        #   papis list --id <QUERY> > stdout.txt 2> stderr.txt
        # so we just error out in that case.
        if not sys.stdout.isatty():
            if not sys.stderr.isatty():
                raise PickerError(
                    "Cannot show the picker when no interactive output "
                    "is available. Both 'stdout' and 'stderr' are not "
                    "connected as TTY interfaces (likely being piped to "
                    "some other process)."
                )

            from contextlib import redirect_stdout

            with redirect_stdout(sys.stderr):
                return run()
        else:
            return run()
