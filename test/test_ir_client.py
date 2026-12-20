"""Batch selection (batches), summary caching (ir_api) and processing (ir_client): grouping, numbered selection and per-analysis error handling.

Run with: python -m pytest test/test_ir_client.py -v
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from ir_export import batches, ir_api, ir_client


def _entry(name: str, start_date: str, workflow: str) -> dict[str, str]:
    return {"name": name, "id": f"id-{name}", "start_date": start_date, "workflow": workflow}


def test_parse_selection_handles_ranges_and_deduplicates() -> None:
    assert batches.parse_selection("1,3-4,3", 5) == [0, 2, 3]


@pytest.mark.parametrize("text", ["0", "6", "4-2", "x", "2-"])
def test_parse_selection_rejects_invalid_input(text: str) -> None:
    with pytest.raises(ir_api.IonReporterError):
        batches.parse_selection(text, 5)


def test_group_batches_groups_by_date_and_workflow_newest_first() -> None:
    entries = [
        _entry("a", "December 09, 2026", "Comprehensive"),
        _entry("b", "December 19, 2026", "BRCA"),
        _entry("c", "December 19, 2026", "Comprehensive"),
        _entry("d", "December 19, 2026", "Comprehensive"),
    ]

    grouped = batches.group_batches(entries)

    assert [(b.start_date, b.workflow, len(b.entries)) for b in grouped] == [
        ("December 19, 2026", "BRCA", 1),
        ("December 19, 2026", "Comprehensive", 2),
        ("December 09, 2026", "Comprehensive", 1),
    ]


def test_load_summary_downloads_missing_file_then_reuses_it(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[str, dict[str, str]]] = []

    def fake_api_get(path: str, params: dict[str, str], token: str) -> list[dict[str, str]]:
        calls.append((path, params))
        return [_entry("a", "December 19, 2026", "Comprehensive")]

    monkeypatch.setattr(ir_api, "api_get", fake_api_get)
    summary_file = tmp_path / "analyses_summary.json"

    first = ir_api.load_summary("token", summary_file)
    second = ir_api.load_summary("token", summary_file)

    assert calls == [("/api/v1/analysis", {"view": "summary"})]
    assert first == second == ir_api.read_summary(summary_file)
    assert not summary_file.with_name(summary_file.name + ".part").exists()


def test_run_single_looks_up_id_from_summary(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    summary_file = tmp_path / "analyses_summary.json"
    summary_file.write_text('[{"name": "a", "id": "id-a"}]', encoding="utf-8")
    fetched: list[tuple[str, str]] = []
    monkeypatch.setattr(ir_client, "SUMMARY_FILE", summary_file)
    monkeypatch.setattr(ir_client, "read_token", lambda: "token")
    monkeypatch.setattr(
        ir_client,
        "get_analysis",
        lambda name, analysis_id, token: fetched.append((name, analysis_id)) or {"status": "SUCCESSFUL"},
    )
    monkeypatch.setattr(ir_client, "export_analysis", lambda analysis, out_root, progress: None)

    ir_client.run_single("a", tmp_path)
    with pytest.raises(ir_client.IonReporterError):
        ir_client.run_single("missing", tmp_path)


def test_print_batches_limits_output_unless_show_all(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="ir_export.batches")
    listed = [batches.Batch(f"December {day:02d}, 2026", "wf", ()) for day in range(1, 26)]

    batches.print_batches(listed)
    limited = "\n".join(caplog.messages)
    caplog.clear()
    batches.print_batches(listed, show_all=True)
    full = "\n".join(caplog.messages)

    assert "  20  " in limited and "  21  " not in limited
    assert "Showing the newest 20 of 25 batches" in limited
    assert "  21  " in full and "Showing" not in full


def test_process_batch_reports_failures_and_continues(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    statuses = {"bad-status": "FAILED", "bad-export": "SUCCESSFUL", "good": "SUCCESSFUL"}
    exported: list[str] = []

    def fake_get_analysis(name: str, analysis_id: str, token: str) -> dict[str, str]:
        return {"name": name, "status": statuses[name]}

    def fake_export(analysis: dict[str, str], out_root: Path, progress: object) -> Path:
        if analysis["name"] == "bad-export":
            raise ir_client.IonReporterError("download failed")
        exported.append(analysis["name"])
        return out_root

    monkeypatch.setattr(ir_client, "get_analysis", fake_get_analysis)
    monkeypatch.setattr(ir_client, "export_analysis", fake_export)
    batch = batches.Batch(
        "December 19, 2026",
        "Comprehensive",
        tuple(_entry(name, "December 19, 2026", "Comprehensive") for name in statuses),
    )

    failures = ir_client.process_batch(batch, "token", tmp_path)

    assert failures == 2
    assert exported == ["good"]


def test_print_selection_lists_each_batch_on_its_own_line(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="ir_export.batches")
    selected = [
        batches.Batch("December 19, 2026", "BRCA", (_entry("a", "December 19, 2026", "BRCA"),)),
        batches.Batch("December 18, 2026", "Comprehensive", (_entry("b", "December 18, 2026", "x"),) * 2),
    ]

    batches.print_selection(selected)

    lines = caplog.messages[1:]
    assert lines == [
        "  December 19, 2026 | BRCA (1 analyses)",
        "  December 18, 2026 | Comprehensive (2 analyses)",
    ]


def test_process_batch_titles_count_across_selected_batches(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    titles: list[str] = []
    monkeypatch.setattr(
        ir_client, "run_analysis", lambda name, analysis_id, token, out_root, title, started=None: titles.append(title)
    )
    first = batches.Batch("December 19, 2026", "A", tuple(_entry(n, "December 19, 2026", "A") for n in "ab"))
    second = batches.Batch("December 18, 2026", "B", tuple(_entry(n, "December 18, 2026", "B") for n in "cd"))

    ir_client.process_batch(first, "token", tmp_path, offset=0, total=4)
    ir_client.process_batch(second, "token", tmp_path, offset=2, total=4)

    assert [title.split(" ", 1)[0] for title in titles] == ["1/4", "2/4", "3/4", "4/4"]
    assert titles[0].startswith("1/4 [December 19, 2026] ") and titles[3].startswith("4/4 [December 18, 2026] ")


def test_ctrl_c_reports_where_it_stopped_and_exits_130(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def interrupted_export(analysis: dict[str, str], out_root: Path, progress: ir_client.StepProgress) -> Path:
        progress.begin(2)
        raise KeyboardInterrupt

    monkeypatch.setattr(ir_client, "get_analysis", lambda name, analysis_id, token: {"status": "SUCCESSFUL"})
    monkeypatch.setattr(ir_client, "export_analysis", interrupted_export)
    monkeypatch.setattr(
        ir_client,
        "run_batch_menu",
        lambda args, started: ir_client.run_analysis("a", "id-a", "token", tmp_path, "2/3 [December 19, 2026] a"),
    )

    assert ir_client.main([]) == 130
    assert "Interrupted by user (Ctrl+C)" in caplog.text
    assert "Stopped at 2/3 [December 19, 2026] a, step 3/4" in caplog.text


def test_download_removes_partial_file_on_ctrl_c(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class InterruptedResponse:
        def __enter__(self) -> InterruptedResponse:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def read(self, size: int) -> bytes:
            raise KeyboardInterrupt

    monkeypatch.setattr(ir_api.urllib.request, "urlopen", lambda url, timeout: InterruptedResponse())
    dest = tmp_path / "variants.zip"

    with pytest.raises(KeyboardInterrupt):
        ir_api.download("https://example.invalid/variants.zip", dest)

    assert not dest.exists() and not dest.with_name(dest.name + ".part").exists()
