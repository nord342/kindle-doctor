"""Tests for kindle_doctor.calibre_probe — fake zips/plists, no real Calibre."""

from __future__ import annotations

import plistlib
import subprocess
import zipfile
from pathlib import Path
from unittest import mock

import pytest

from kindle_doctor import calibre_probe, platform_probe
from kindle_doctor.calibre_probe import (
    _is_dedrm_compatible,
    calibre_config_dir,
    calibre_version,
    dedrm_plugin_info,
    kindle_for_mac_info,
)


def _fake_completed(stdout: str, returncode: int = 0):
    return subprocess.CompletedProcess(
        args=["calibre", "--version"],
        returncode=returncode,
        stdout=stdout,
        stderr="",
    )


def test_calibre_version_parsed_when_present(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(calibre_probe, "command_exists", lambda name: True)
    with mock.patch.object(
        platform_probe.subprocess,
        "run",
        return_value=_fake_completed("calibre (calibre 7.6)\n"),
    ):
        assert calibre_version() == "7.6"


def test_calibre_version_none_when_absent(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(calibre_probe, "command_exists", lambda name: False)
    assert calibre_version() is None


def test_dedrm_plugin_info_reads_version_from_zip(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    # Build a fake calibre config dir with a real (tiny) DeDRM.zip.
    config_dir = tmp_path / "calibre"
    plugins_dir = config_dir / "plugins"
    plugins_dir.mkdir(parents=True)

    zip_path = plugins_dir / "DeDRM.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(
            "__init__.py",
            "PLUGIN_NAME = 'DeDRM'\nPLUGIN_VERSION = (10, 0, 3)\n",
        )
        zf.writestr("plugin-import-name-dedrm.txt", "")

    monkeypatch.setattr(calibre_probe, "calibre_config_dir", lambda: config_dir)

    info = dedrm_plugin_info()
    assert info is not None
    assert info.version == "10.0.3"
    assert info.path == zip_path


def test_dedrm_plugin_info_none_when_no_plugin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    config_dir = tmp_path / "calibre"
    (config_dir / "plugins").mkdir(parents=True)
    monkeypatch.setattr(calibre_probe, "calibre_config_dir", lambda: config_dir)
    assert dedrm_plugin_info() is None


def test_dedrm_plugin_info_unknown_version_zip(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    config_dir = tmp_path / "calibre"
    plugins_dir = config_dir / "plugins"
    plugins_dir.mkdir(parents=True)
    zip_path = plugins_dir / "DeDRM_plugin.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("README.md", "no version info here")

    monkeypatch.setattr(calibre_probe, "calibre_config_dir", lambda: config_dir)
    info = dedrm_plugin_info()
    assert info is not None
    assert info.version == "installed (version unknown)"


def test_kindle_for_mac_plist_parsing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(platform_probe, "is_macos", lambda: True)

    plist_path = tmp_path / "Info.plist"
    with open(plist_path, "wb") as fh:
        plistlib.dump({"CFBundleShortVersionString": "1.40"}, fh)

    monkeypatch.setattr(
        calibre_probe, "_kindle_app_info_path", lambda: plist_path
    )
    info = kindle_for_mac_info()
    assert info is not None
    assert info.version == "1.40"
    assert info.is_dedrm_compatible is True


def test_kindle_for_mac_modern_version_not_compatible(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(platform_probe, "is_macos", lambda: True)
    plist_path = tmp_path / "Info.plist"
    with open(plist_path, "wb") as fh:
        plistlib.dump({"CFBundleShortVersionString": "2.3"}, fh)
    monkeypatch.setattr(
        calibre_probe, "_kindle_app_info_path", lambda: plist_path
    )
    info = kindle_for_mac_info()
    assert info is not None
    assert info.version == "2.3"
    assert info.is_dedrm_compatible is False


def test_version_compatibility_logic():
    assert _is_dedrm_compatible("1.40") is True
    assert _is_dedrm_compatible("1.31") is True
    assert _is_dedrm_compatible("2.0") is False
    assert _is_dedrm_compatible("2.3") is False
    # Unparseable -> assume incompatible so the user still gets warned.
    assert _is_dedrm_compatible("garbage") is False


def test_calibre_config_dir_per_os(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(platform_probe, "home", lambda: tmp_path)
    monkeypatch.setattr(platform_probe, "is_macos", lambda: True)
    monkeypatch.setattr(platform_probe, "is_linux", lambda: False)
    assert calibre_config_dir() == tmp_path / "Library" / "Preferences" / "calibre"

    monkeypatch.setattr(platform_probe, "is_macos", lambda: False)
    monkeypatch.setattr(platform_probe, "is_linux", lambda: True)
    assert calibre_config_dir() == tmp_path / ".config" / "calibre"
