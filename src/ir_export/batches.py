"""Group analyses into batches (same start date and workflow) and let the user pick batches by number."""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from .ir_api import Analysis, IonReporterError

logger = logging.getLogger(__name__)

LIST_LIMIT: Final = 20
START_DATE_FORMAT: Final = "%B %d, %Y"
BLUE: Final = "\033[34m"
RESET: Final = "\033[0m"


@dataclass(frozen=True)
class Batch:
    """All analyses of one workflow started on one date."""

    start_date: str
    workflow: str
    entries: tuple[Analysis, ...]


def _parse_start_date(value: str) -> datetime:
    try:
        return datetime.strptime(value, START_DATE_FORMAT)
    except ValueError:
        return datetime.min


def group_batches(entries: Sequence[Analysis]) -> list[Batch]:
    """Group analyses by (start_date, workflow); newest date first, then by workflow name."""
    groups: dict[tuple[str, str], list[Analysis]] = {}
    for entry in entries:
        key = (str(entry.get("start_date") or ""), str(entry.get("workflow") or ""))
        groups.setdefault(key, []).append(entry)
    batches = [Batch(start, workflow, tuple(items)) for (start, workflow), items in groups.items()]
    batches.sort(key=lambda batch: batch.workflow)
    batches.sort(key=lambda batch: _parse_start_date(batch.start_date), reverse=True)
    return batches


def parse_selection(text: str, count: int) -> list[int]:
    """Parse a 1-based selection such as ``1,3-5`` into unique 0-based indices."""
    indices: dict[int, None] = {}
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        low_text, separator, high_text = part.partition("-")
        try:
            low = int(low_text)
            high = int(high_text) if separator else low
        except ValueError as exc:
            raise IonReporterError(f"Invalid selection {part!r}") from exc
        if not 1 <= low <= high <= count:
            raise IonReporterError(f"Selection {part!r} is outside 1-{count}")
        for number in range(low, high + 1):
            indices[number - 1] = None
    return list(indices)


def print_batches(batches: Sequence[Batch], show_all: bool = False) -> None:
    shown = len(batches) if show_all else min(LIST_LIMIT, len(batches))
    logger.info(f"{'No.':>4}  {'Start date':<18} {'Analyses':>8}  Workflow")
    # Newest batches are numbered first; log them last so they sit next to the prompt.
    for number in reversed(range(1, shown + 1)):
        batch = batches[number - 1]
        logger.info(f"{number:>4}  {batch.start_date:<18} {len(batch.entries):>8}  {batch.workflow}")
    if shown < len(batches):
        logger.info("Showing the newest %d of %d batches; use --show-all to list all.", shown, len(batches))


def print_selection(selected: Sequence[Batch]) -> None:
    """List the chosen batches, one per line in blue, before any analysis is processed."""
    total = sum(len(batch.entries) for batch in selected)
    blue, reset = (BLUE, RESET) if sys.stderr.isatty() else ("", "")
    logger.info("Processing %d batch(es), %d analyses:", len(selected), total)
    for batch in selected:
        logger.info("%s  %s | %s (%d analyses)%s", blue, batch.start_date, batch.workflow, len(batch.entries), reset)


def choose_batches(batches: Sequence[Batch], show_all: bool = False) -> list[Batch]:
    print_batches(batches, show_all)
    try:
        answer = input("Select batch numbers (e.g. 1,3-5; empty to cancel): ").strip()
    except EOFError:
        return []
    return [batches[index] for index in parse_selection(answer, len(batches))]
