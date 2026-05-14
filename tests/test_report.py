"""Tests for kindle_doctor.report — JSON, summary line, exit code."""

from __future__ import annotations

import json

from rich.console import Console

from kindle_doctor.checks import CheckResult
from kindle_doctor.report import (
    counts,
    exit_code,
    render_json,
    render_table,
    summary_line,
)


def _sample_results() -> list[CheckResult]:
    return [
        CheckResult(
            id="usb_enumeration",
            title="Kindle present on USB",
            status="pass",
            detail="Found Amazon USB device.",
            fix=None,
        ),
        CheckResult(
            id="disk_space",
            title="Kindle has free space",
            status="warn",
            detail="Only 40 MB free.",
            fix="Remove unused books.",
        ),
        CheckResult(
            id="volume_mounted",
            title="Kindle volume mounted",
            status="fail",
            detail="No Kindle volume mounted.",
            fix="Check the cable and USB port.",
        ),
        CheckResult(
            id="dedrm_plugin",
            title="DeDRM plugin installed",
            status="skip",
            detail="Skipped — Calibre is not installed.",
            fix=None,
        ),
    ]


def test_render_json_is_valid_and_complete():
    results = _sample_results()
    payload = json.loads(render_json(results))
    assert isinstance(payload, list)
    assert len(payload) == 4
    ids = {entry["id"] for entry in payload}
    assert ids == {
        "usb_enumeration",
        "disk_space",
        "volume_mounted",
        "dedrm_plugin",
    }
    # Every entry exposes the full CheckResult shape.
    for entry in payload:
        assert set(entry) == {"id", "title", "status", "detail", "fix"}


def test_summary_line_counts_correctly():
    results = _sample_results()
    line = summary_line(results)
    assert "1 passed" in line
    assert "1 warning" in line
    assert "1 failed" in line
    assert "1 skipped" in line
    assert counts(results) == (1, 1, 1, 1)


def test_summary_line_pluralization():
    all_pass = [
        CheckResult("a", "A", "pass", "ok", None),
        CheckResult("b", "B", "pass", "ok", None),
    ]
    line = summary_line(all_pass)
    assert "2 passed" in line
    assert "0 warnings" in line
    assert "0 failed" in line
    # No skipped checks -> the skipped segment is omitted.
    assert "skipped" not in line


def test_exit_code_reflects_failures():
    assert exit_code(_sample_results()) == 1
    healthy = [
        CheckResult("a", "A", "pass", "ok", None),
        CheckResult("b", "B", "warn", "meh", "do something"),
        CheckResult("c", "C", "skip", "n/a", None),
    ]
    # Warnings and skips alone do not fail the run.
    assert exit_code(healthy) == 0


def test_render_table_does_not_crash():
    # Render to a string buffer; we only assert it produces output and the
    # Fix lines appear for non-pass checks.
    console = Console(record=True, width=100)
    render_table(_sample_results(), console=console)
    text = console.export_text()
    assert "Fix:" in text
    assert "1 passed" in text
