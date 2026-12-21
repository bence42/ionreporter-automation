# Processing design

The split below is deliberate. Keep it when adding or changing pipelines.

## Layout

- `src/ir_export/analysis_processing.py`: the **workflow-agnostic framework** only. It reads
  `analysis_settings.txt`, reads the `-full.tsv` from an export zip, and writes xlsx files. It also
  defines the `Processor` signature and has `process_analysis`, which picks the pipeline by `WorkFlow`.
  Nothing specific to one workflow belongs here.
- `src/ir_export/pipelines/__init__.py`: the `PROCESSORS` registry, which maps each casefolded
  Ion Reporter `WorkFlow` name to a `Processor`.
- `src/ir_export/pipelines/<pipeline>.py`: one module per pipeline. It holds all of that pipeline's
  functions and globals: column mappings, filter emulators, output naming, sheet names and constants.
  Example: `oncomine_v3.py`.

## Rules

- To add a pipeline, create a new module in `pipelines/` and register it in `PROCESSORS`.
  Do not add workflow-specific code to `analysis_processing.py`.
- Pipelines import from the framework, never the other way round. `process_analysis` imports
  `PROCESSORS` inside the function on purpose, to avoid a circular import.
- Pipelines do not import each other. If several pipelines need the same pipeline-level code,
  move it into a shared module under `pipelines/` at that point, not before.
- Each pipeline has its own regression test against manually curated workbooks. Its test data goes
  in `test/automated/<PIPELINE>/` (raw exports) and `test/manual/<PIPELINE>/` (expected workbooks).
  Example: `test/test_oca_dna_variant_match.py` with the `OCA_DNA` folders.
  Run the tests with `venv/bin/python -m pytest`.
