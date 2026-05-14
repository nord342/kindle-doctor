"""Tests for kindle_doctor.checks — every probe mocked, no real hardware."""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest

from kindle_doctor import checks
from kindle_doctor.checks import (
    _Context,
    check_calibre_installed,
    check_clippings_present,
    check_dedrm_plugin,
    check_device_readable,
    check_disk_space,
    check_kindle_app_compatibility,
    check_python_platform_supported,
    check_usb_enumeration,
    check_usb_is_mass_storage,
    check_volume_mounted,
    list_checks,
    run_all_checks,
)
from kindle_doctor.platform_probe import MountedVolume, UsbDevice


def _amazon_device(is_mass_storage: bool = True) -> UsbDevice:
    return UsbDevice(
        name="Amazon Kindle",
        vendor_id=0x1949,
        product_id=0x0004,
        vendor_name="Amazon",
        serial="G000AA0000000000",
        is_mass_storage=is_mass_storage,
    )


def _kindle_volume(path: Path, free_bytes: int = 2_000_000_000) -> MountedVolume:
    return MountedVolume(
        path=path,
        name="KINDLE",
        fs_type="msdos",
        total_bytes=4_000_000_000,
        free_bytes=free_bytes,
    )


def _ctx(
    *,
    usb: list[UsbDevice] | None = None,
    volumes: list[MountedVolume] | None = None,
    amazon: UsbDevice | None = None,
    kindle_volume: MountedVolume | None = None,
    calibre_version: str | None = None,
) -> _Context:
    return _Context(
        usb_devices=usb or [],
        volumes=volumes or [],
        amazon_usb=amazon,
        kindle_volume=kindle_volume,
        calibre_version=calibre_version,
    )


# --------------------------------------------------------------------------
# usb_enumeration
# --------------------------------------------------------------------------
def test_usb_enumeration_fail_when_no_amazon_device():
    result = check_usb_enumeration(_ctx())
    assert result.status == "fail"
    assert result.fix is not None
    assert "different cable" in result.fix


def test_usb_enumeration_pass_when_amazon_present():
    dev = _amazon_device()
    result = check_usb_enumeration(_ctx(usb=[dev], amazon=dev))
    assert result.status == "pass"
    assert result.fix is None


# --------------------------------------------------------------------------
# usb_is_mass_storage
# --------------------------------------------------------------------------
def test_usb_mass_storage_skipped_when_no_amazon_device():
    result = check_usb_is_mass_storage(_ctx())
    assert result.status == "skip"


def test_usb_mass_storage_warn_when_not_storage_capable():
    dev = _amazon_device(is_mass_storage=False)
    result = check_usb_is_mass_storage(_ctx(usb=[dev], amazon=dev))
    assert result.status == "warn"
    assert result.fix is not None
    assert "charge-only cable" in result.fix


def test_usb_mass_storage_pass_when_storage_capable():
    dev = _amazon_device(is_mass_storage=True)
    result = check_usb_is_mass_storage(_ctx(usb=[dev], amazon=dev))
    assert result.status == "pass"
    assert result.fix is None


# --------------------------------------------------------------------------
# volume_mounted
# --------------------------------------------------------------------------
def test_volume_mounted_skipped_when_no_usb():
    assert check_volume_mounted(_ctx()).status == "skip"


def test_volume_mounted_fail_when_usb_but_no_volume():
    dev = _amazon_device()
    result = check_volume_mounted(_ctx(usb=[dev], amazon=dev))
    assert result.status == "fail"
    assert result.fix is not None


def test_volume_mounted_pass(fake_kindle_volume: Path):
    dev = _amazon_device()
    vol = _kindle_volume(fake_kindle_volume)
    result = check_volume_mounted(
        _ctx(usb=[dev], amazon=dev, volumes=[vol], kindle_volume=vol)
    )
    assert result.status == "pass"


# --------------------------------------------------------------------------
# device_readable
# --------------------------------------------------------------------------
def test_device_readable_skipped_without_volume():
    assert check_device_readable(_ctx()).status == "skip"


def test_device_readable_pass_on_fake_kindle(fake_kindle_volume: Path):
    vol = _kindle_volume(fake_kindle_volume)
    result = check_device_readable(_ctx(kindle_volume=vol))
    assert result.status == "pass"
    assert "5.16.2.1.1" in result.detail


# --------------------------------------------------------------------------
# disk_space
# --------------------------------------------------------------------------
def test_disk_space_warn_when_low(fake_kindle_volume: Path):
    vol = _kindle_volume(fake_kindle_volume, free_bytes=10 * 1024 * 1024)
    result = check_disk_space(_ctx(kindle_volume=vol))
    assert result.status == "warn"
    assert result.fix is not None


def test_disk_space_pass_when_ample(fake_kindle_volume: Path):
    vol = _kindle_volume(fake_kindle_volume, free_bytes=2_000_000_000)
    result = check_disk_space(_ctx(kindle_volume=vol))
    assert result.status == "pass"


# --------------------------------------------------------------------------
# clippings_present
# --------------------------------------------------------------------------
def test_clippings_present_pass(fake_kindle_volume: Path):
    vol = _kindle_volume(fake_kindle_volume)
    result = check_clippings_present(_ctx(kindle_volume=vol))
    assert result.status == "pass"


def test_clippings_present_warn_when_missing(tmp_path: Path):
    root = tmp_path / "KINDLE"
    (root / "documents").mkdir(parents=True)
    (root / "system").mkdir(parents=True)
    vol = _kindle_volume(root)
    result = check_clippings_present(_ctx(kindle_volume=vol))
    assert result.status == "warn"
    assert result.fix is not None


# --------------------------------------------------------------------------
# calibre_installed / dedrm_plugin
# --------------------------------------------------------------------------
def test_calibre_installed_warn_when_absent():
    result = check_calibre_installed(_ctx(calibre_version=None))
    assert result.status == "warn"
    assert "calibre-ebook.com" in (result.fix or "")


def test_calibre_installed_pass_when_present():
    result = check_calibre_installed(_ctx(calibre_version="7.6"))
    assert result.status == "pass"


def test_dedrm_check_skipped_when_calibre_absent():
    result = check_dedrm_plugin(_ctx(calibre_version=None))
    assert result.status == "skip"


def test_dedrm_check_warn_when_plugin_missing(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(checks.calibre_probe, "dedrm_plugin_info", lambda: None)
    result = check_dedrm_plugin(_ctx(calibre_version="7.6"))
    assert result.status == "warn"
    assert result.fix is not None


def test_dedrm_check_pass_when_plugin_found(monkeypatch: pytest.MonkeyPatch):
    fake = checks.calibre_probe.DedrmInfo(
        path=Path("/fake/DeDRM.zip"), version="10.0.3"
    )
    monkeypatch.setattr(
        checks.calibre_probe, "dedrm_plugin_info", lambda: fake
    )
    result = check_dedrm_plugin(_ctx(calibre_version="7.6"))
    assert result.status == "pass"


# --------------------------------------------------------------------------
# kindle_app_compatibility
# --------------------------------------------------------------------------
def test_kindle_app_compat_skipped_on_linux(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(checks.platform_probe, "is_macos", lambda: False)
    result = check_kindle_app_compatibility(_ctx())
    assert result.status == "skip"


def test_kindle_app_compat_warn_on_modern_version(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(checks.platform_probe, "is_macos", lambda: True)
    fake = checks.calibre_probe.KindleAppInfo(
        version="2.3", is_dedrm_compatible=False
    )
    monkeypatch.setattr(
        checks.calibre_probe, "kindle_for_mac_info", lambda: fake
    )
    result = check_kindle_app_compatibility(_ctx())
    assert result.status == "warn"
    assert "2.3" in (result.fix or "")


def test_kindle_app_compat_pass_when_app_absent(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(checks.platform_probe, "is_macos", lambda: True)
    monkeypatch.setattr(
        checks.calibre_probe, "kindle_for_mac_info", lambda: None
    )
    result = check_kindle_app_compatibility(_ctx())
    assert result.status == "pass"


# --------------------------------------------------------------------------
# python_platform_supported
# --------------------------------------------------------------------------
def test_platform_supported_pass_on_macos(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(checks.platform_probe, "is_macos", lambda: True)
    monkeypatch.setattr(checks.platform_probe, "is_linux", lambda: False)
    assert check_python_platform_supported(_ctx()).status == "pass"


def test_platform_supported_warn_on_windows(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(checks.platform_probe, "is_macos", lambda: False)
    monkeypatch.setattr(checks.platform_probe, "is_linux", lambda: False)
    monkeypatch.setattr(checks.platform_probe, "is_windows", lambda: True)
    result = check_python_platform_supported(_ctx())
    assert result.status == "warn"
    assert "experimental" in (result.fix or "")


# --------------------------------------------------------------------------
# run_all_checks / list_checks (integration, fully mocked)
# --------------------------------------------------------------------------
def test_list_checks_returns_all_ids():
    ids = [cid for cid, _desc in list_checks()]
    assert "usb_enumeration" in ids
    assert "dedrm_plugin" in ids
    assert len(ids) == 10


def test_run_all_checks_everything_healthy(
    monkeypatch: pytest.MonkeyPatch, fake_kindle_volume: Path
):
    dev = _amazon_device(is_mass_storage=True)
    vol = _kindle_volume(fake_kindle_volume)

    monkeypatch.setattr(
        checks.platform_probe, "list_usb_devices", lambda: [dev]
    )
    monkeypatch.setattr(
        checks.platform_probe, "list_mounted_volumes", lambda: [vol]
    )
    monkeypatch.setattr(
        checks.calibre_probe, "calibre_version", lambda: "7.6"
    )
    monkeypatch.setattr(
        checks.calibre_probe,
        "dedrm_plugin_info",
        lambda: checks.calibre_probe.DedrmInfo(
            path=Path("/fake/DeDRM.zip"), version="10.0.3"
        ),
    )
    # macOS path: app absent -> pass; force macOS so the check doesn't skip.
    monkeypatch.setattr(checks.platform_probe, "is_macos", lambda: True)
    monkeypatch.setattr(checks.platform_probe, "is_linux", lambda: False)
    monkeypatch.setattr(checks.platform_probe, "is_windows", lambda: False)
    monkeypatch.setattr(
        checks.calibre_probe, "kindle_for_mac_info", lambda: None
    )

    results = run_all_checks()
    statuses = {r.id: r.status for r in results}
    # Nothing should fail in a fully healthy environment.
    assert "fail" not in statuses.values()
    assert statuses["usb_enumeration"] == "pass"
    assert statuses["volume_mounted"] == "pass"
    assert statuses["dedrm_plugin"] == "pass"


def test_run_all_checks_no_kindle_cascades(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(checks.platform_probe, "list_usb_devices", lambda: [])
    monkeypatch.setattr(
        checks.platform_probe, "list_mounted_volumes", lambda: []
    )
    monkeypatch.setattr(checks.calibre_probe, "calibre_version", lambda: None)
    monkeypatch.setattr(checks.platform_probe, "is_macos", lambda: False)
    monkeypatch.setattr(checks.platform_probe, "is_linux", lambda: True)

    results = run_all_checks()
    statuses = {r.id: r.status for r in results}
    assert statuses["usb_enumeration"] == "fail"
    # Downstream device checks skip rather than crash.
    assert statuses["usb_is_mass_storage"] == "skip"
    assert statuses["volume_mounted"] == "skip"
    assert statuses["device_readable"] == "skip"
    # Every non-pass, non-skip result must carry a fix.
    for r in results:
        if r.status in ("warn", "fail"):
            assert r.fix is not None
