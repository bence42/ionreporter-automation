"""Processing pipeline of the "Oncomine Comprehensive v3 - w4.3 - DNA - Single Sample" workflow.

Writes ``OCA_<number>.xlsx`` with the Ion Reporter filtered variants and, if the applied filter
chain is Oncomine Variants (5.20), the Oncomine Extended 5.20 emulation.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import ClassVar, Final

from ..analysis_processing import (
    AnalysisExportError,
    AnalysisSettings,
    Row,
    read_full_tsv,
    write_xlsx,
)

__all__ = [
    "EXTENDED_SHEET_NAME",
    "VARIANTS_SHEET_NAME",
    "OncomineExtended520",
    "process_oncomine_v3_w43_dna_single",
]

logger = logging.getLogger(__name__)

WORKFLOW: Final = "Oncomine Comprehensive v3 - w4.3 - DNA - Single Sample"
EMULATED_FILTER_CHAIN: Final = ("Oncomine Variants", "5.20")
ANALYSIS_NUMBER_PATTERN: Final = re.compile(r"^(\d+)_")
VARIANTS_SHEET_NAME: Final = "variants"
EXTENDED_SHEET_NAME: Final = "extended"


def _field(row: Mapping[str, str | None], key: str) -> str:
    """Return a row value as a string; missing keys and short TSV lines yield ``""``."""
    return row.get(key) or ""


def _max_float(values: Iterable[str]) -> float | None:
    """Return the largest value parseable as float, or ``None`` if none is."""
    parsed: list[float] = []
    for value in values:
        try:
            parsed.append(float(value))
        except ValueError:
            continue
    return max(parsed, default=None)


def _min_float(values: Iterable[str]) -> float | None:
    """Return the smallest value parseable as float, or ``None`` if none is."""
    parsed: list[float] = []
    for value in values:
        try:
            parsed.append(float(value))
        except ValueError:
            continue
    return min(parsed, default=None)


def _at_most(value: float | None, limit: float) -> bool:
    return value is None or value <= limit


ONCOMINE_COLUMN: Final = "Oncomine Variant Annotator v3.3"
ONCOMINE_ANNOTATION: Final = re.compile(r"Oncomine=\[([^\]]*)\]")


def _oncomine_field(key: str) -> Callable[[Row], str]:
    """Return an extractor for ``key`` from the ``Oncomine=[...]`` annotation of a row."""

    def extract(row: Row) -> str:
        match = ONCOMINE_ANNOTATION.search(_field(row, ONCOMINE_COLUMN))
        if match is None:
            return ""
        pairs = {k: v for k, _, v in (part.partition("=") for part in match.group(1).split(";"))}
        return pairs.get(key, "")

    return extract


# Exported CSV columns in wanted.txt order: header -> source TSV column or extractor.
EXPORT_COLUMNS: Final[Mapping[str, str | Callable[[Row], str]]] = {
    "Locus": "locus",
    "Genotype": "genotype",
    "Oncomine Variant Class": _oncomine_field("type"),
    "Oncomine Gene Class": _oncomine_field("class"),
    "Genes": "gene",
    "Amino Acid Change": "protein",
    "Copy Number": "cnv_ratio",
    "Ref": "ref",
    "Type": "type",
    "No Call Reason": "no_call_reason",
    "Allele Ratio": "allele_ratio",
    "CNV Confidence": "confidence",
}
EXPORT_HEADERS: Final[list[str]] = list(EXPORT_COLUMNS)


def export_rows(rows: Iterable[Row]) -> list[Row]:
    """Project TSV rows onto ``EXPORT_COLUMNS``."""
    return [
        {
            header: source(row) if callable(source) else _field(row, source)
            for header, source in EXPORT_COLUMNS.items()
        }
        for row in rows
    ]


class OncomineExtended520:
    """Emulator of the Ion Reporter 5.20 filter chain "Oncomine Extended (5.20)".

    Expression in Ion Reporter::

        ( Oncomine OR ( Variant Type AND Filter ) OR ( __Variant Type__1 AND Minor Allele Frequency
          AND 5000Exomes Global MAF(20161108) AND ExAC GAF(1) AND ( NOT UCSC Common SNPs OR __Variant Type__2 )
          AND ( Variant Effect OR Location ) ) OR ClinVar(20220709) )

    The sub-filter parameters come from the Ion Reporter filter definition (``extended_520.txt``).
    The Minor Allele Frequency, 5000Exomes Global MAF and ExAC GAF filters are all set to
    "includes unannotated variants" in Ion Reporter, so a variant without a value passes them.
    The UCSC Common SNPs filter is approximated, since the export has no such column.

    Validated against the manual extended sheets of 21 samples.

    MNV frequency rule (deviation from the export's annotation values)
    ------------------------------------------------------------------
    For an MNV, the export's ``maf``, ``5000Exomes`` and ``exac`` fields contain the frequencies of
    every database record the MNV *overlaps*. Ion Reporter's frequency filters, however, apparently
    match annotations only at the variant's *start position* (the documented ``locus``/``allele``
    annotation hit levels). Therefore:

    *If an MNV's ``maf`` equals the ``maf`` of an SNV called separately in the same sample at a later
    position inside the MNV (start + 1 .. start + len(ref) - 1), the MNV's ``maf``, ``5000Exomes``
    and ``exac`` values are ignored, i.e. treated as unannotated, for the rare-and-functional check.*

    Since all three frequency filters "include unannotated variants", the MNV then passes them, and
    the variant effect / location decides. Only the filter decision changes; the written row keeps
    the exported values. The rule reproduces two manual rows and adds none elsewhere in the 21 samples:

    * 4255 ``chr4:55141050 GGCCCG/.`` (PDGFRA p.[Ser566Gly;Pro567=]): common SNP rs1873778 at +5.
    * 4120 ``chr13:28636083 AA/.`` (FLT3 p.[Asp96=;Ala97Ser]): common SNP rs7338903 at +1.

    Counter-example kept out correctly: 4117/4151 ``chr19:15285052``, where the common SNP
    (rs1044006) is at the MNV's start position, so its frequency applies.
    This rule is inferred from these samples and the Ion Reporter documentation; it is not
    confirmed by Thermo Fisher.
    """

    NAME: ClassVar[str] = "Oncomine Extended 5.20"

    CNV_TYPES: ClassVar[frozenset[str]] = frozenset({"CNV"})
    CNV_FILTERS: ClassVar[frozenset[str]] = frozenset({"GAIN", "LOSS"})
    VARIANT_TYPES_1: ClassVar[frozenset[str]] = frozenset({"SNV", "INDEL", "MNV"})
    VARIANT_TYPES_2: ClassVar[frozenset[str]] = frozenset({"INDEL", "MNV"})
    # Population-frequency filters pass values in [0, 1e-6] and, as in Ion Reporter
    # ("includes unannotated variants"), variants without a value (see ``_at_most``).
    MAX_MAF: ClassVar[float] = 1e-6
    MAX_5000EXOMES_GMAF: ClassVar[float] = 1e-6
    MAX_EXAC_GAF: ClassVar[float] = 1e-6
    # Export columns ignored for MNVs whose frequency comes from an inner SNV (see class docstring).
    FREQUENCY_FIELDS: ClassVar[tuple[str, ...]] = ("maf", "5000Exomes", "exac")
    # The export has no UCSC Common SNPs column; approximated by dbSNP MAF >= 1 %.
    COMMON_SNP_MAF: ClassVar[float] = 0.01
    VARIANT_EFFECTS: ClassVar[frozenset[str]] = frozenset({
        "missense", "nonsense", "stoploss",
        "frameshiftinsertion", "frameshiftdeletion", "frameshiftblocksubstitution",
        "nonframeshiftinsertion", "nonframeshiftdeletion", "nonframeshiftblocksubstitution",
    })
    LOCATIONS: ClassVar[frozenset[str]] = frozenset({"splicesite_5", "splicesite_3"})
    # ClinVar values accepted by the filter, excluding "Conflicting interpretations" entries.
    # The filter definition lists Benign and Uncertain values too, but keeping them adds many
    # variants that the manual extended sheets do not contain.
    CLINVAR_VALUES: ClassVar[frozenset[str]] = frozenset({
        "Likely pathogenic", "Likely pathogenic| Affects", "Likely pathogenic| association",
        "Likely pathogenic| drug response", "Likely pathogenic| other", "Likely pathogenic| risk factor",
        "Pathogenic", "Pathogenic/Likely pathogenic", "Pathogenic/Likely pathogenic| drug response",
        "Pathogenic/Likely pathogenic| other", "Pathogenic/Likely pathogenic| risk factor",
        "Pathogenic/Likely risk allele", "Pathogenic| Affects", "Pathogenic| association",
        "Pathogenic| association| protective", "Pathogenic| confers sensitivity",
        "Pathogenic| drug response", "Pathogenic| drug response| other", "Pathogenic| other",
        "Pathogenic| protective", "Pathogenic| risk factor",
    })

    @staticmethod
    def maf(row: Row) -> float | None:
        return _max_float(_field(row, "maf").split(","))

    @staticmethod
    def gmaf_5000exomes(row: Row) -> float | None:
        return _max_float(re.findall(r"GMAF=([^:]+)", _field(row, "5000Exomes")))

    @staticmethod
    def exac_gaf(row: Row) -> float | None:
        match = re.search(r"AF_Adj=([^:]+)", _field(row, "exac"))
        return _min_float(match.group(1).split(";")) if match else None


    @staticmethod
    def is_oncomine(row: Row) -> bool:
        return bool(_field(row, "Oncomine Variant Annotator v3.3").strip())

    def is_cnv_call(self, row: Row) -> bool:
        return row.get("type") in self.CNV_TYPES and row.get("filter") in self.CNV_FILTERS

    def is_rare_functional(self, row: Row) -> bool:
        variant_type = _field(row, "type")
        if variant_type not in self.VARIANT_TYPES_1:
            return False

        maf = self.maf(row)
        is_rare = (
            _at_most(maf, self.MAX_MAF)
            and _at_most(self.gmaf_5000exomes(row), self.MAX_5000EXOMES_GMAF)
            and _at_most(self.exac_gaf(row), self.MAX_EXAC_GAF)
        )
        if not is_rare:
            return False

        is_common_snp = maf is not None and maf >= self.COMMON_SNP_MAF
        if is_common_snp and variant_type not in self.VARIANT_TYPES_2:
            return False

        effects = {effect.lower() for effect in re.split(r"[|,;]", _field(row, "function")) if effect}
        locations = {
            part.split(":")[1].lower() for part in _field(row, "location").split("|") if ":" in part
        }
        return not effects.isdisjoint(self.VARIANT_EFFECTS) or not locations.isdisjoint(self.LOCATIONS)

    def is_clinvar_pathogenic(self, row: Row) -> bool:
        return _field(row, "clinvar") in self.CLINVAR_VALUES

    @staticmethod
    def snv_mafs(rows: Iterable[Row]) -> dict[str, set[str]]:
        """Return the non-empty ``maf`` values of the SNV rows, keyed by locus."""
        index: dict[str, set[str]] = {}
        for row in rows:
            if _field(row, "type") == "SNV" and _field(row, "maf"):
                index.setdefault(_field(row, "locus"), set()).add(_field(row, "maf"))
        return index

    @staticmethod
    def has_inner_snv_frequency(row: Row, snv_mafs: Mapping[str, set[str]]) -> bool:
        """Whether an MNV's ``maf`` comes from an SNV called at a later position inside the MNV."""
        maf = _field(row, "maf")
        if _field(row, "type") != "MNV" or not maf:
            return False
        chrom, _, start = _field(row, "locus").rpartition(":")
        if not start.isdigit():
            return False
        first = int(start)
        return any(
            maf in snv_mafs.get(f"{chrom}:{position}", ())
            for position in range(first + 1, first + len(_field(row, "ref")))
        )

    def passes(self, row: Row, snv_mafs: Mapping[str, set[str]] | None = None) -> bool:
        """Apply the filter chain; pass ``snv_mafs`` (see :meth:`snv_mafs`) to enable the MNV frequency rule."""
        frequency_row = row
        if snv_mafs is not None and self.has_inner_snv_frequency(row, snv_mafs):
            frequency_row = {**row, **dict.fromkeys(self.FREQUENCY_FIELDS, "")}
        return (
            self.is_oncomine(row)
            or self.is_cnv_call(row)
            or self.is_rare_functional(frequency_row)
            or self.is_clinvar_pathogenic(row)
        )

    def apply(self, rows: Iterable[Row]) -> list[Row]:
        rows = list(rows)
        snv_mafs = self.snv_mafs(rows)
        return [row for row in rows if self.passes(row, snv_mafs)]


def oca_xlsx_name(analysis_dir: Path) -> str:
    """Return ``OCA_<number>.xlsx``, where ``<number>`` leads the analysis name (``4083`` in ``4083_26_v2_<uuid>``)."""
    match = ANALYSIS_NUMBER_PATTERN.match(analysis_dir.name)
    if match is None:
        raise AnalysisExportError(f"Analysis name {analysis_dir.name!r} does not start with a number")
    return f"OCA_{match.group(1)}.xlsx"


def process_oncomine_v3_w43_dna_single(
    settings: AnalysisSettings, filtered_zip: Path, unfiltered_zip: Path, analysis_dir: Path
) -> list[Path]:
    """Export the Ion Reporter filtered variants and, if applicable, the Oncomine Extended 5.20 emulation."""
    _, rows = read_full_tsv(filtered_zip)
    sheets: dict[str, list[Row]] = {VARIANTS_SHEET_NAME: export_rows(rows)}
    logger.debug("%d variants (Ion Reporter filtered export)", len(rows))

    if settings.has_filter_chain(*EMULATED_FILTER_CHAIN):
        emulator = OncomineExtended520()
        _, rows = read_full_tsv(unfiltered_zip)
        kept = emulator.apply(rows)
        sheets[EXTENDED_SHEET_NAME] = export_rows(kept)
        logger.debug("%d/%d variants (%s emulator)", len(kept), len(rows), emulator.NAME)
    else:
        logger.debug(
            "Skipping %s emulation: applied filter chain is %s (%s), not %s (%s)",
            OncomineExtended520.NAME,
            settings.filter_name,
            settings.filter_version,
            *EMULATED_FILTER_CHAIN,
        )

    xlsx_path = analysis_dir / oca_xlsx_name(analysis_dir)
    write_xlsx(xlsx_path, sheets, EXPORT_HEADERS)
    logger.debug("%s: sheets %s", xlsx_path, ", ".join(sheets))
    return [xlsx_path]
