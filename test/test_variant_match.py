"""Check that manually curated OCA_*.xlsx variant tables match the production processing output.

Each ``automated/<id>_*`` folder holds the raw Ion Reporter ``_Filtered`` and ``_All`` zips. The
production ``process_analysis`` is run on them into a temporary directory. Each manual workbook's
``variants`` sheet is compared with the filtered CSV and its ``extended`` sheet with the Oncomine
Extended 5.20 CSV. The CSV header must equal ``WANTED_COLUMNS`` exactly, in order. Row order may
differ; the comparison is a multiset of ``(locus, genotype)`` keys, so every variant must appear
the same number of times on both sides.

Run with: python -m pytest test/test_variant_match.py -v
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

import openpyxl
import pytest

from ir_export import analysis_processing

TEST_DIR = Path(__file__).resolve().parent
MANUAL_DIR = TEST_DIR / "manual"
AUTOMATED_DIR = TEST_DIR / "automated"

# 4510's manual sheet is known to be incorrect, so it is excluded from comparison.
IGNORED_SAMPLES = frozenset({"4510"})

SHEET_TO_CSV = {
    "variants": analysis_processing.VARIANTS_CSV_NAME,
    "extended": analysis_processing.EXTENDED_CSV_NAME,
}

WANTED_COLUMNS = [
    "Locus",
    "Genotype",
    "Oncomine Variant Class",
    "Oncomine Gene Class",
    "Genes",
    "Amino Acid Change",
    "Copy Number",
    "Ref",
    "Type",
    "No Call Reason",
    "Allele Ratio",
    "CNV Confidence",
]


def _normalise(value: object) -> str:
    return "" if value is None else str(value).strip()


def _manual_keys(workbook: Path, sheet: str) -> Counter[tuple[str, str]]:
    wb = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
    try:
        rows = [row for row in wb[sheet].iter_rows(values_only=True) if any(c is not None for c in row)]
    finally:
        wb.close()
    if not rows:
        return Counter()
    header = [_normalise(h).lower() for h in rows[0]]
    locus_idx, genotype_idx = header.index("locus"), header.index("genotype")
    return Counter(
        (_normalise(row[locus_idx]), _normalise(row[genotype_idx])) for row in rows[1:]
    )


def _process_folder(folder: Path, output_dir: Path) -> None:
    """Run the production processing on the raw zips in ``folder``, writing CSVs to ``output_dir``."""
    filtered = list(folder.glob("*_Filtered.zip"))
    unfiltered = list(folder.glob("*_All.zip"))
    assert len(filtered) == 1 and len(unfiltered) == 1, f"Expected one _Filtered and one _All zip in {folder}"
    analysis_processing.process_analysis(filtered[0], unfiltered[0], output_dir)


@pytest.fixture(scope="session")
def processed_dir(tmp_path_factory: pytest.TempPathFactory):
    """Return a cached function mapping an automated folder to its processed output directory."""
    cache: dict[Path, Path] = {}

    def get(folder: Path) -> Path:
        if folder not in cache:
            output_dir = tmp_path_factory.mktemp(folder.name)
            _process_folder(folder, output_dir)
            cache[folder] = output_dir
        return cache[folder]

    return get


def _csv_header(csv_path: Path) -> list[str]:
    with csv_path.open(newline="", encoding="utf-8") as handle:
        return next(csv.reader(handle))


def _automated_keys(csv_path: Path) -> Counter[tuple[str, str]]:
    with csv_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = {name.lower(): name for name in (reader.fieldnames or [])}
        locus_col, genotype_col = fields["locus"], fields["genotype"]
        return Counter(
            (_normalise(row[locus_col]), _normalise(row[genotype_col])) for row in reader
        )


def _collect_cases() -> list[tuple[str, Path, Path]]:
    cases = []
    for workbook in sorted(MANUAL_DIR.glob("OCA_*.xlsx")):
        match = re.fullmatch(r"OCA_(\d+)\.xlsx", workbook.name)
        if not match:
            continue
        sample = match.group(1)
        if sample in IGNORED_SAMPLES:
            continue
        folders = sorted(AUTOMATED_DIR.glob(f"{sample}_*"))
        folders = [f for f in folders if f.is_dir()]
        cases.append((sample, workbook, folders[0] if len(folders) == 1 else None))
    return cases


CASES = _collect_cases()
PARAMS = [
    pytest.param(sample, workbook, folder, sheet, id=f"{sample}-{sheet}")
    for sample, workbook, folder in CASES
    for sheet in SHEET_TO_CSV
]


def test_every_manual_file_has_one_automated_folder() -> None:
    assert CASES, f"No OCA_*.xlsx files found in {MANUAL_DIR}"
    missing = [sample for sample, _, folder in CASES if folder is None]
    assert not missing, f"No single automated folder for samples: {missing}"


@pytest.mark.parametrize("sample, workbook, folder, sheet", PARAMS)
def test_variants_match(
    sample: str, workbook: Path, folder: Path | None, sheet: str, processed_dir
) -> None:
    if folder is None:
        pytest.skip(f"No automated folder for {sample}")
    csv_path = processed_dir(folder) / SHEET_TO_CSV[sheet]
    if not csv_path.is_file():
        pytest.fail(f"Production processing did not write {csv_path.name} for {sample}")

    header = _csv_header(csv_path)
    assert header == WANTED_COLUMNS, (
        f"OCA_{sample} [{sheet}] columns do not match WANTED_COLUMNS\n"
        f"expected: {WANTED_COLUMNS}\nactual:   {header}"
    )

    manual = _manual_keys(workbook, sheet)
    automated = _automated_keys(csv_path)

    only_manual = manual - automated
    only_automated = automated - manual
    message = []
    if only_manual:
        message.append(f"only in manual ({sum(only_manual.values())}): {sorted(only_manual.elements())}")
    if only_automated:
        message.append(f"only in automated ({sum(only_automated.values())}): {sorted(only_automated.elements())}")
    assert not message, f"OCA_{sample} [{sheet}] manual={sum(manual.values())} automated={sum(automated.values())}\n" + "\n".join(message)
