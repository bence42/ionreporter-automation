"""Terminal feedback for processing one analysis: one rich line with a title, a step bar, a spinner and elapsed time.

The line is drawn on stderr and only when it is a terminal; otherwise the module stays silent and logging carries the messages.
While the line is live, rich redirects ``sys.stderr`` so that log records print above it (see ``CurrentStderrHandler``).
"""

from __future__ import annotations

import logging
import sys
import time
from datetime import timedelta
from types import TracebackType
from typing import Any, Final, TextIO

from rich.console import Console
from rich.progress import BarColumn, Progress, ProgressColumn, SpinnerColumn, Task, TextColumn, TimeElapsedColumn
from rich.text import Text

BAR_WIDTH: Final = 40


class CurrentStderrHandler(logging.StreamHandler):
    """Write to whatever ``sys.stderr`` is at emit time, so records go through rich's redirect above a live progress line."""

    @property
    def stream(self) -> Any:
        return sys.stderr

    @stream.setter
    def stream(self, _value: Any) -> None:
        pass


class GlobalElapsedColumn(ProgressColumn):
    """Elapsed time since ``started`` (a ``time.monotonic()`` value), shown in parentheses."""

    def __init__(self, started: float) -> None:
        super().__init__()
        self._started = started

    def render(self, task: Task) -> Text:
        return Text(f"({timedelta(seconds=int(time.monotonic() - self._started))})", style="cyan")


class StepProgress:
    """One terminal line: title, a bar with a cell per step, the step counter, a spinner, the elapsed time and,
    when ``global_started`` is given, the elapsed time since then.

    Use as a context manager: the line is closed on exit, also when an exception escapes. A ``KeyboardInterrupt``
    passing through gets a note naming the title and the active step, so the interrupt report can say where it stopped.
    """

    def __init__(
        self,
        step_count: int,
        title: str,
        stream: TextIO | None = None,
        enabled: bool | None = None,
        global_started: float | None = None,
    ) -> None:
        stream = stream if stream is not None else sys.stderr
        self.enabled = stream.isatty() if enabled is None else enabled
        columns: list[ProgressColumn] = [
            TextColumn("{task.fields[title]}", markup=False),
            BarColumn(bar_width=BAR_WIDTH, complete_style="green", finished_style="green"),
            TextColumn("{task.fields[step]}/{task.total}"),
            SpinnerColumn("dots"),
            TimeElapsedColumn(),
        ]
        if global_started is not None:
            columns.append(GlobalElapsedColumn(global_started))
        self._progress = Progress(
            *columns,
            console=Console(file=stream, force_terminal=self.enabled),
            disable=not self.enabled,
        )
        self._step_count = step_count
        self._title = title
        self._step = 0
        self._task = self._progress.add_task("", total=step_count, title=title, step=0)
        self._progress.start()

    def __enter__(self) -> StepProgress:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()
        if isinstance(exc, KeyboardInterrupt):
            exc.add_note(f"{self._title}, step {self._step + 1}/{self._step_count}")

    def begin(self, step: int) -> None:
        """Make ``step`` (0-based) the active step; the steps before it count as completed."""
        self._step = step
        self._progress.update(self._task, completed=step, step=step + 1)

    def finish(self) -> None:
        """Fill every cell and end the line."""
        self._progress.update(self._task, completed=self._step_count, step=self._step_count)
        self.close()

    def close(self) -> None:
        """End the progress line so that later log output starts on a new line; safe to call more than once."""
        self._progress.stop()
