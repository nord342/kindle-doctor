"""Tests for kindle_doctor.cli — typer CliRunner, everything mocked."""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest
from typer.testing import CliRunner

from kindle_doctor import __version__, cli
from kindle_doctor.checks import CheckResult
from kindle_doctor.platform_probe import MountedVolume

runner = CliRunner()


def test_version_flag_prints_version():
    result = runner.invoke(cli.app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_list_checks_lists_ids():
    result = runner.invoke(cli.app, ["list-checks"])
    assert result.exit_code == 0
    assert "usb_enumeration" in result.output
    assert "dedrm_plugin" in result.output
    assert "python_platform_supported" in result.output


def test_check_exits_zero_when_all_healthy(monkeypatch: pytest.MonkeyPatch):
    healthy = [
        CheckResult("usb_enumeration", "USB", "pass", "ok", None),
        CheckResult("disk_space", "Space", "pass", "ok", None),
    ]
    monkeypatch.setattr(cli, "run_all_checks", lambda: healthy)
    result = runner.invoke(cli.app, ["check"])
    assert result.exit_code == 0
    assert "2 passed" in result.output


def test_check_exits_one_when_a_check_fails(monkeypatch: pytest.MonkeyPatch):
    failing = [
        CheckResult("usb_enumeration", "USB", "pass", "ok", None),
        CheckResult(
            "volume_mounted",
            "Volume",
            "fail",
            "no volume",
            "check your cable",
        ),
    ]
    monkeypatch.setattr(cli, "run_all_checks", lambda: failing)
    result = runner.invoke(cli.app, ["check"])
    assert result.exit_code == 1
    assert "Fix:" in result.output


def test_check_json_output(monkeypatch: pytest.MonkeyPatch):
    healthy = [CheckResult("usb_enumeration", "USB", "pass", "ok", None)]
    monkeypatch.setattr(cli, "run_all_checks", lambda: healthy)
    result = runner.invoke(cli.app, ["check", "--json"])
    assert result.exit_code == 0
    assert '"usb_enumeration"' in result.output


def test_info_no_kindle_prints_clean_message(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        cli.platform_probe, "list_mounted_volumes", lambda: []
    )
    result = runner.invoke(cli.app, ["info"])
    assert result.exit_code == 0
    assert "No Kindle detected" in result.output


def test_info_with_fake_kindle(
    monkeypatch: pytest.MonkeyPatch, fake_kindle_volume: Path
):
    vol = MountedVolume(
        path=fake_kindle_volume,
        name="KINDLE",
        fs_type="msdos",
        total_bytes=4_000_000_000,
        free_bytes=2_000_000_000,
    )
    monkeypatch.setattr(
        cli.platform_probe, "list_mounted_volumes", lambda: [vol]
    )
    result = runner.invoke(cli.app, ["info"])
    assert result.exit_code == 0
    assert "5.16.2.1.1" in result.output
    assert "Detected Kindle" in result.output


def test_watch_detects_kindle_and_runs_checks(
    monkeypatch: pytest.MonkeyPatch, fake_kindle_volume: Path
):
    vol = MountedVolume(
        path=fake_kindle_volume,
        name="KINDLE",
        fs_type="msdos",
        total_bytes=4_000_000_000,
        free_bytes=2_000_000_000,
    )
    monkeypatch.setattr(
        cli.platform_probe, "list_mounted_volumes", lambda: [vol]
    )
    monkeypatch.setattr(
        cli,
        "run_all_checks",
        lambda: [CheckResult("usb_enumeration", "USB", "pass", "ok", None)],
    )
    # Should detect immediately without sleeping.
    with mock.patch.object(cli.time, "sleep") as sleeper:
        result = runner.invoke(cli.app, ["watch", "--timeout", "4"])
    assert result.exit_code == 0
    assert "Kindle detected" in result.output
    sleeper.assert_not_called()


def test_watch_times_out_when_no_kindle(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        cli.platform_probe, "list_mounted_volumes", lambda: []
    )
    with mock.patch.object(cli.time, "sleep"):
        result = runner.invoke(cli.app, ["watch", "--timeout", "4"])
    assert result.exit_code == 1
    assert "Timed out" in result.output
