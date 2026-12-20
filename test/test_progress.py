"""Progress line: silent when not a terminal, title, step counter and bar when enabled.

Run with: python -m pytest test/test_progress.py -v
"""

from __future__ import annotations

import io
import time

from ir_export.progress import StepProgress


def test_step_progress_is_silent_when_disabled() -> None:
    stream = io.StringIO()
    progress = StepProgress(4, "1/2 name", stream=stream, enabled=False)

    progress.begin(1)
    progress.finish()

    assert stream.getvalue() == ""


def test_step_progress_shows_title_and_step_counter() -> None:
    stream = io.StringIO()
    progress = StepProgress(4, "1/2 name", stream=stream, enabled=True)

    progress.begin(1)
    progress.close()

    output = stream.getvalue()
    assert "1/2 name" in output
    assert "2/4" in output


def test_finish_fills_the_counter_and_close_is_safe_to_call_twice() -> None:
    stream = io.StringIO()
    progress = StepProgress(4, "name", stream=stream, enabled=True)

    progress.begin(0)
    progress.finish()
    progress.close()

    assert "4/4" in stream.getvalue()
    assert "\n" in stream.getvalue()


def test_line_shows_global_elapsed_since_the_given_start() -> None:
    stream = io.StringIO()
    started = time.monotonic() - 3725.9  # truncates to one hour, two minutes, five seconds, like rich's timer
    progress = StepProgress(4, "name", stream=stream, enabled=True, global_started=started)

    progress.close()

    assert "(1:02:05)" in stream.getvalue()

def test_context_manager_ends_the_line_when_an_exception_escapes() -> None:
    stream = io.StringIO()
    try:
        with StepProgress(4, "name", stream=stream, enabled=True) as progress:
            progress.begin(1)
            raise RuntimeError("boom")
    except RuntimeError:
        pass

    assert not progress._progress.live.is_started


def test_global_elapsed_is_omitted_without_a_start() -> None:
    stream = io.StringIO()
    StepProgress(4, "name", stream=stream, enabled=True).close()

    assert "(0:" not in stream.getvalue()


def test_log_records_print_through_the_live_line() -> None:
    import logging

    from ir_export.progress import CurrentStderrHandler

    stream = io.StringIO()
    log = logging.getLogger("test_progress_live")
    log.propagate = False
    log.addHandler(CurrentStderrHandler())
    try:
        with StepProgress(4, "name", stream=stream, enabled=True):
            log.warning("mid-step warning")
    finally:
        log.handlers.clear()

    assert "mid-step warning" in stream.getvalue()
