"""Tests for kindle_doctor.platform_probe — all subprocess calls mocked."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest import mock

import pytest

from kindle_doctor import platform_probe
from kindle_doctor.platform_probe import (
    AMAZON_VENDOR_ID,
    MountedVolume,
    list_usb_devices,
)
from tests.conftest import read_fixture


def _fake_completed(stdout: str, returncode: int = 0):
    return subprocess.CompletedProcess(
        args=["fake"], returncode=returncode, stdout=stdout, stderr=""
    )


def test_amazon_vendor_id_constant():
    assert AMAZON_VENDOR_ID == 0x1949


def test_list_usb_devices_macos_parses_vendor_ids(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(platform_probe.sys, "platform", "darwin")
    canned = read_fixture("system_profiler_usb.json")

    with mock.patch.object(
        platform_probe.subprocess, "run", return_value=_fake_completed(canned)
    ):
        devices = list_usb_devices()

    vids = {d.vendor_id for d in devices}
    assert AMAZON_VENDOR_ID in vids
    assert 0x046D in vids  # Logitech, non-Amazon

    amazon = next(d for d in devices if d.vendor_id == AMAZON_VENDOR_ID)
    assert amazon.product_id == 0x0004
    assert amazon.is_mass_storage is True  # has a Media/volumes key
    assert amazon.serial == "G000AA0000000000"

    logitech = next(d for d in devices if d.vendor_id == 0x046D)
    assert logitech.is_mass_storage is False


def test_list_usb_devices_macos_non_storage_kindle(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(platform_probe.sys, "platform", "darwin")
    canned = read_fixture("system_profiler_usb_no_storage.json")

    with mock.patch.object(
        platform_probe.subprocess, "run", return_value=_fake_completed(canned)
    ):
        devices = list_usb_devices()

    amazon = next(d for d in devices if d.vendor_id == AMAZON_VENDOR_ID)
    # No Media / volumes / bsd_name -> not mass storage.
    assert amazon.is_mass_storage is False


def test_list_usb_devices_timeout_returns_empty(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(platform_probe.sys, "platform", "darwin")

    def _raise(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="system_profiler", timeout=5)

    with mock.patch.object(platform_probe.subprocess, "run", side_effect=_raise):
        assert list_usb_devices() == []


def test_list_usb_devices_missing_binary_returns_empty(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(platform_probe.sys, "platform", "darwin")

    with mock.patch.object(
        platform_probe.subprocess, "run", side_effect=FileNotFoundError
    ):
        assert list_usb_devices() == []


def test_list_usb_devices_linux_parses_lsusb(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(platform_probe.sys, "platform", "linux")
    canned = read_fixture("lsusb.txt")

    monkeypatch.setattr(platform_probe, "command_exists", lambda name: True)
    # sysfs lookup for mass-storage will find nothing in the test env.
    with mock.patch.object(
        platform_probe.subprocess, "run", return_value=_fake_completed(canned)
    ):
        devices = list_usb_devices()

    vids = {d.vendor_id for d in devices}
    assert AMAZON_VENDOR_ID in vids
    amazon = next(d for d in devices if d.vendor_id == AMAZON_VENDOR_ID)
    assert amazon.product_id == 0x0004


def test_list_mounted_volumes_linux_filters_proc_mounts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr(platform_probe.sys, "platform", "linux")
    media_dir = tmp_path / "media" / "user" / "KINDLE"
    media_dir.mkdir(parents=True)

    proc_mounts = (
        "proc /proc proc rw,nosuid 0 0\n"
        "/dev/sda1 / ext4 rw,relatime 0 0\n"
        f"/dev/sdb1 {media_dir} vfat rw,relatime 0 0\n"
        "tmpfs /run/lock tmpfs rw 0 0\n"
    )

    real_read_text = Path.read_text

    def fake_read_text(self, *args, **kwargs):
        if str(self) == "/proc/mounts":
            return proc_mounts
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake_read_text)
    volumes = platform_probe.list_mounted_volumes()

    paths = {str(v.path) for v in volumes}
    assert str(media_dir) in paths
    assert "/" not in paths  # root filesystem filtered out
    kindle = next(v for v in volumes if str(v.path) == str(media_dir))
    assert kindle.fs_type == "vfat"
    assert isinstance(kindle, MountedVolume)
