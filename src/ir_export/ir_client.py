"""Download Ion Reporter analysis variant exports and process them according to the analysis workflow."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from collections.abc import Mapping, Sequence
from datetime import timedelta
from pathlib import Path, PurePosixPath
from typing import Any, Final

from .analysis_processing import AnalysisExportError, process_analysis
from .batches import Batch, choose_batches, group_batches, print_batches, print_selection
from .interrupt import report_interrupt
from .ir_api import (
    SUMMARY_FILE,
    IonReporterError,
    download,
    filename_from_url,
    get_analysis,
    load_summary,
    read_token,
)
from .progress import CurrentStderrHandler, StepProgress

logger = logging.getLogger(__name__)

SUCCESSFUL_STATUS: Final = "SUCCESSFUL"
EXPECTED_IR_VERSION: Final = "5.20"
DOWNLOAD_KEYS: Final = ("filtered_variants", "unfiltered_variants")
# Progress steps: 0 = fetch details, 1..2 = the downloads, 3 = processing.
PROCESS_STEP: Final = len(DOWNLOAD_KEYS) + 1
STEP_COUNT: Final = PROCESS_STEP + 1
RED: Final = "\033[31m"
YELLOW: Final = "\033[33m"
RESET: Final = "\033[0m"
HANDLED_ERRORS: Final = (IonReporterError, AnalysisExportError)
# INFO carries no prefix so progress lines stay plain; the other levels keep theirs.
LEVEL_PREFIXES: Final = {logging.DEBUG: "DEBUG: ", logging.INFO: "", logging.WARNING: "WARNING: ", logging.ERROR: "ERROR: "}


class ColorFormatter(logging.Formatter):
    """Color warnings yellow and errors red."""

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        if record.levelno >= logging.ERROR:
            return f"{RED}{text}{RESET}"
        if record.levelno >= logging.WARNING:
            return f"{YELLOW}{text}{RESET}"
        return text


def _safe_dir_name(name: str) -> str:
    """Reject analysis names that would escape the output directory."""
    if not name or name in {".", ".."} or Path(name).name != name or PurePosixPath(name).name != name:
        raise IonReporterError(f"Unsafe analysis name for a directory: {name!r}")
    return name


def export_analysis(analysis: Mapping[str, Any], out_root: Path, progress: StepProgress) -> Path:
    """Download the analysis variant exports into ``out_root`` and process them; return the analysis dir."""
    name = _safe_dir_name(str(analysis.get("name") or analysis.get("id") or ""))
    version = analysis.get("ion_reporter_version")
    if version and version != EXPECTED_IR_VERSION:
        logger.warning("%s was run on Ion Reporter %s (expected %s)", name, version, EXPECTED_IR_VERSION)

    links: Mapping[str, str] = analysis.get("data_links") or {}
    missing = [key for key in DOWNLOAD_KEYS if not links.get(key)]
    if missing:
        raise IonReporterError(f"No download link for {', '.join(missing)} in {name}")

    raw_dir = out_root / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    zips: list[Path] = []
    for step, key in enumerate(DOWNLOAD_KEYS, start=1):
        progress.begin(step)
        zips.append(raw_dir / filename_from_url(links[key]))
        download(links[key], zips[-1])

    progress.begin(PROCESS_STEP)
    analysis_dir = out_root / name
    analysis_dir.mkdir(parents=True, exist_ok=True)
    filtered_zip, unfiltered_zip = zips
    process_analysis(filtered_zip, unfiltered_zip, analysis_dir)
    return analysis_dir


def run_analysis(
    name: str, analysis_id: str, token: str, out_root: Path, title: str, global_started: float | None = None
) -> Path:
    """Fetch, download and process one analysis behind a progress line titled ``title``."""
    with StepProgress(STEP_COUNT, title, global_started=global_started) as progress:
        if not progress.enabled:
            logger.info(title)
        progress.begin(0)
        analysis = get_analysis(name, analysis_id, token)
        status = analysis.get("status")
        if status != SUCCESSFUL_STATUS:
            raise IonReporterError(f"status is {status!r}, expected {SUCCESSFUL_STATUS}; skipped")
        analysis_dir = export_analysis(analysis, out_root, progress)
        progress.finish()
    return analysis_dir


def process_batch(
    batch: Batch,
    token: str,
    out_root: Path,
    global_started: float | None = None,
    offset: int = 0,
    total: int | None = None,
) -> int:
    """Run every analysis in ``batch``, reporting and skipping failures; return the number that failed.

    ``offset`` is the number of analyses already processed before this batch and ``total`` the number of
    analyses in the whole selection, so titles count across batches.
    """
    red, reset = (RED, RESET) if sys.stderr.isatty() else ("", "")
    total = total if total is not None else len(batch.entries)
    failures = 0
    for index, entry in enumerate(batch.entries, start=offset + 1):
        name = str(entry.get("name") or "")
        analysis_id = str(entry.get("id") or "")
        label = name or analysis_id
        try:
            run_analysis(
                name, analysis_id, token, out_root, f"{index}/{total} [{batch.start_date}] {label}", global_started
            )
        except HANDLED_ERRORS as exc:
            failures += 1
            logger.error("%s[error]%s %s: %s", red, reset, label, exc)
    return failures


def run_single(name: str, out_root: Path) -> None:
    token = read_token()
    entry = next((item for item in load_summary(token, SUMMARY_FILE) if item.get("name") == name), None)
    if entry is None:
        raise IonReporterError(f"Analysis {name!r} is not in {SUMMARY_FILE}; delete that file to refresh it")
    run_analysis(name, str(entry.get("id") or ""), token, out_root, name)


def run_batch_menu(args: argparse.Namespace, started: float) -> int | None:
    """List or choose batches and process them; return the failure count, or None when nothing was run."""
    token = read_token()
    batches = group_batches(load_summary(token, SUMMARY_FILE))
    if args.list:
        print_batches(batches, args.show_all)
        return None
    selected = choose_batches(batches, args.show_all)
    if not selected:
        logger.info("Nothing selected")
        return None
    print_selection(selected)
    total = sum(len(batch.entries) for batch in selected)
    failures = 0
    processed = 0
    for batch in selected:
        logger.debug("Batch %s | %s (%d analyses)", batch.start_date, batch.workflow, len(batch.entries))
        failures += process_batch(batch, token, args.out, global_started=started, offset=processed, total=total)
        processed += len(batch.entries)
    return failures


def report_result(started: float, failures: int) -> int:
    elapsed = timedelta(seconds=round(time.monotonic() - started))
    if failures:
        logger.error("%d analysis(es) failed after %s", failures, elapsed)
        return 1
    logger.info("Done in %s", elapsed)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", help="Analysis name (process a single analysis)")
    parser.add_argument("--list", action="store_true", help="List analysis batches (start date and workflow) and exit")
    parser.add_argument("--show-all", action="store_true", help="Show every batch instead of the newest 20")
    parser.add_argument(
        "--out", type=Path, default=Path("processed"), help="Output directory (one sub-folder per analysis)"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    return parser.parse_args(argv)


def setup_logging(verbose: bool) -> None:
    for level, prefix in LEVEL_PREFIXES.items():
        logging.addLevelName(level, prefix)
    handler = CurrentStderrHandler()
    handler.setFormatter(ColorFormatter("%(levelname)s%(message)s"))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=[handler])


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    setup_logging(args.verbose)
    started = time.monotonic()
    try:
        if args.name:
            run_single(args.name, args.out)
            return report_result(started, 0)
        failures = run_batch_menu(args, started)
        return 0 if failures is None else report_result(started, failures)
    except KeyboardInterrupt as exc:
        return report_interrupt(exc, started)
    except HANDLED_ERRORS as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
