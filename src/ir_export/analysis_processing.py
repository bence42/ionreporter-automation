"""Framework for the workflow-specific processing of Ion Reporter analysis exports.

The pipeline is chosen from the export's ``Workflow_Settings/Analysis_Settings/analysis_settings.txt``:
the ``WorkFlow`` line selects a processor registered in :mod:`ir_export.pipelines`, which may use the
``Applied Filter Chain`` line (name and version) to decide which optional steps run.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import zipfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from openpyxl import Workbook

__all__ = [
    "AnalysisExportError",
    "AnalysisSettings",
    "Processor",
    "Row",
    "parse_analysis_settings",
    "process_analysis",
    "read_full_tsv",
    "read_settings",
    "write_xlsx",
]

logger = logging.getLogger(__name__)

type Row = dict[str, str]
type Processor = Callable[[AnalysisSettings, Path, Path, Path], list[Path]]

FULL_TSV_PATTERN: Final = re.compile(r"(^|/)Variants/[^/]+/[^/]+-full\.tsv$")
SETTINGS_PATTERN: Final = re.compile(r"(^|/)Workflow_Settings/Analysis_Settings/analysis_settings\.txt$")


class AnalysisExportError(Exception):
    """Raised when an Ion Reporter export archive does not have the expected content."""


@dataclass(frozen=True, slots=True)
class AnalysisSettings:
    workflow: str | None
    filter_name: str | None
    filter_version: str | None

    def has_filter_chain(self, name: str, version: str) -> bool:
        return (
            self.filter_name is not None
            and self.filter_name.casefold() == name.casefold()
            and self.filter_version == version
        )


def _setting(text: str, key: str) -> str | None:
    """Return the value of a ``Key: value`` line, matching the key case- and whitespace-insensitively."""
    key_pattern = r"\s+".join(re.escape(word) for word in key.split())
    match = re.search(rf"^[ \t]*{key_pattern}[ \t]*:[ \t]*(.*?)[ \t]*$", text, re.MULTILINE | re.IGNORECASE)
    return match.group(1).strip() if match else None


def _split_version(value: str | None) -> tuple[str | None, str | None]:
    """Split ``'Oncomine Variants (5.20)'`` into ``('Oncomine Variants', '5.20')``."""
    if value is None:
        return None, None
    match = re.match(r"^(.*?)\s*\(([^()]*)\)$", value)
    return (match.group(1), match.group(2)) if match else (value, None)


def parse_analysis_settings(text: str) -> AnalysisSettings:
    workflow = _setting(text, "WorkFlow")
    filter_name, filter_version = _split_version(_setting(text, "Applied Filter Chain"))
    return AnalysisSettings(workflow or None, filter_name or None, filter_version)


def _find_member(archive: zipfile.ZipFile, pattern: re.Pattern[str]) -> str | None:
    """Return the single archive member matching ``pattern``; ``None`` if there is none or several."""
    members = [name for name in archive.namelist() if pattern.search(name)]
    return members[0] if len(members) == 1 else None


def read_settings(zip_path: Path) -> AnalysisSettings | None:
    """Return the settings of an Ion Reporter export zip, or ``None`` if it has no unique settings file."""
    with zipfile.ZipFile(zip_path) as archive:
        member = _find_member(archive, SETTINGS_PATTERN)
        if member is None:
            return None
        text = archive.read(member).decode("utf-8", errors="replace")
    return parse_analysis_settings(text)


def read_full_tsv(zip_path: Path) -> tuple[list[str], list[Row]]:
    """Return ``(columns, rows)`` of the ``Variants/<sample>/<sample>-full.tsv`` inside an export zip.

    Raises:
        AnalysisExportError: if the archive does not contain exactly one such TSV, or it has no header.
    """
    with zipfile.ZipFile(zip_path) as archive:
        member = _find_member(archive, FULL_TSV_PATTERN)
        if member is None:
            raise AnalysisExportError(f"Expected exactly one *-full.tsv in {zip_path}")
        text = archive.read(member).decode("utf-8")

    lines = [line for line in text.splitlines() if not line.startswith("##")]
    if lines and lines[0].startswith("# "):
        lines[0] = lines[0].removeprefix("# ")
    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter="\t")
    rows: list[Row] = list(reader)
    if reader.fieldnames is None:
        raise AnalysisExportError(f"{member} in {zip_path} has no header row")
    return list(reader.fieldnames), rows


def write_xlsx(path: Path, sheets: Mapping[str, Iterable[Mapping[str, str]]], columns: Sequence[str]) -> None:
    """Write each sheet's rows under ``columns`` as a header row; empty values become blank cells."""
    workbook = Workbook(write_only=True)
    for title, rows in sheets.items():
        sheet = workbook.create_sheet(title)
        sheet.append(list(columns))
        for row in rows:
            sheet.append([row.get(column) or None for column in columns])
    workbook.save(path)


def process_analysis(filtered_zip: Path, unfiltered_zip: Path, analysis_dir: Path) -> list[Path]:
    """Run the processing chain matching the export's workflow and return the files written.

    Exports without a WorkFlow setting or with an unknown workflow are skipped with a warning.
    """
    # Imported here because the pipelines import this module.
    from .pipelines import PROCESSORS

    settings = read_settings(unfiltered_zip)
    if settings is None or settings.workflow is None:
        logger.warning("No analysis_settings.txt WorkFlow in %s; skipping export", unfiltered_zip)
        return []

    processor = PROCESSORS.get(settings.workflow.casefold())
    if processor is None:
        logger.warning("No processing chain for workflow %r; skipping export", settings.workflow)
        return []

    logger.debug(
        "Workflow: %s | filter chain: %s (%s)", settings.workflow, settings.filter_name, settings.filter_version
    )
    return processor(settings, filtered_zip, unfiltered_zip, analysis_dir)
