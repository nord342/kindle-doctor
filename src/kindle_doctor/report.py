"""Rendering: rich tables, JSON, summary lines, and exit codes."""

from __future__ import annotations

import json
from dataclasses import asdict

from rich.console import Console
from rich.table import Table
from rich.text import Text

from kindle_doctor.checks import CheckResult

# Status -> (icon, rich colour).
_STATUS_STYLE: dict[str, tuple[str, str]] = {
    "pass": ("✓", "green"),  # ✓
    "warn": ("⚠", "yellow"),  # ⚠
    "fail": ("✗", "red"),  # ✗
    "skip": ("·", "dim"),  # ·
}


def _icon(status: str) -> Text:
    icon, colour = _STATUS_STYLE.get(status, ("?", "white"))
    return Text(icon, style=colour)


def render_table(results: list[CheckResult], console: Console | None = None) -> None:
    """Print a rich table of results, with indented Fix: lines for failures."""
    console = console or Console()

    table = Table(
        show_header=True,
        header_style="bold",
        expand=False,
        pad_edge=False,
    )
    table.add_column("", width=2, no_wrap=True)
    table.add_column("Check", style="bold", no_wrap=True)
    table.add_column("Detail", overflow="fold")

    for result in results:
        table.add_row(_icon(result.status), result.title, result.detail)

    console.print(table)

    # Fix lines, grouped under the table for readability.
    has_fixes = any(r.fix for r in results if r.status in ("warn", "fail"))
    if has_fixes:
        console.print()
        for result in results:
            if result.status in ("warn", "fail") and result.fix:
                _icon_text = _icon(result.status)
                header = Text("  ")
                header.append(_icon_text)
                header.append(" ")
                header.append(result.title, style="bold")
                console.print(header)
                fix_line = Text("    Fix: ", style="cyan")
                fix_line.append(result.fix, style="default")
                console.print(fix_line)
                console.print()

    console.print(summary_line(results))


def counts(results: list[CheckResult]) -> tuple[int, int, int, int]:
    """Return ``(passed, warnings, failed, skipped)``."""
    passed = sum(1 for r in results if r.status == "pass")
    warnings = sum(1 for r in results if r.status == "warn")
    failed = sum(1 for r in results if r.status == "fail")
    skipped = sum(1 for r in results if r.status == "skip")
    return passed, warnings, failed, skipped


def summary_line(results: list[CheckResult]) -> str:
    """Human-readable one-liner, e.g. ``3 passed · 1 warning · 1 failed``."""
    passed, warnings, failed, skipped = counts(results)

    def _plural(n: int, singular: str) -> str:
        return f"{n} {singular}" if n == 1 else f"{n} {singular}s"

    parts = [
        f"{passed} passed",
        _plural(warnings, "warning"),
        # "failed" reads the same in singular and plural.
        f"{failed} failed",
    ]
    if skipped:
        parts.append(f"{skipped} skipped")
    return " · ".join(parts)


def render_json(results: list[CheckResult]) -> str:
    """Serialise results as a JSON array string."""
    payload = [asdict(r) for r in results]
    return json.dumps(payload, indent=2)


def exit_code(results: list[CheckResult]) -> int:
    """Return 1 if any check failed, else 0. Warnings do not fail the run."""
    return 1 if any(r.status == "fail" for r in results) else 0
