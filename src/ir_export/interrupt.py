"""Ctrl+C handling: report where an interrupted run stopped and return the shell's exit code for it.

``StepProgress`` adds a note naming the analysis and step to a ``KeyboardInterrupt`` that passes through it;
analyses that failed earlier have already been logged one by one.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Final

logger = logging.getLogger(__name__)

INTERRUPTED_EXIT: Final = 130  # 128 + SIGINT, the shell convention for Ctrl+C


def report_interrupt(exc: KeyboardInterrupt, started: float) -> int:
    """Log that the run was stopped by Ctrl+C and where; ``started`` is a ``time.monotonic()`` value."""
    elapsed = timedelta(seconds=round(time.monotonic() - started))
    logger.warning("Interrupted by user (Ctrl+C) after %s", elapsed)
    for note in getattr(exc, "__notes__", ()):
        logger.warning("Stopped at %s", note)
    return INTERRUPTED_EXIT
