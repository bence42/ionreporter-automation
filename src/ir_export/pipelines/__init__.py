"""Registry of the workflow-specific processing pipelines.

To add a pipeline, implement a :data:`~ir_export.analysis_processing.Processor` in its own module
here and register it in :data:`PROCESSORS` under its Ion Reporter ``WorkFlow`` name.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from ..analysis_processing import Processor
from . import oncomine_v3

__all__ = ["PROCESSORS"]

# Known workflows, keyed by casefolded WorkFlow name.
PROCESSORS: Final[Mapping[str, Processor]] = {
    oncomine_v3.WORKFLOW.casefold(): oncomine_v3.process_oncomine_v3_w43_dna_single,
}
