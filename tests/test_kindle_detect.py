"""Tests for kindle_doctor.kindle_detect — fake volumes only, no real Kindle."""

from __future__ import annotations

from pathlib import Path

from kindle_doctor.kindle_detect import (
    KNOWN_AMAZON_PRODUCT_IDS,
    find_kindle_volume,
    guess_model,
    is_kindle_volume,
    read_device_info,
)
from kindle_doctor.platform_probe import MountedVolume, UsbDevice


def _volume(path: Path, name: str | None = None) -> MountedVolume:
    return MountedVolume(
        path=path,
        name=name if name is not None else path.name,
        fs_type="msdos",
        total_bytes=4_000_000_000,
        free_bytes=2_000_000_000,
    )


def test_find_kindle_volume_detects_real_looking_volume(fake_kindle_volume: Path):
    volumes = [_volume(fake_kindle_volume)]
    found = find_kindle_volume(volumes)
    assert found is not None
    assert found.path == fake_kindle_volume


def test_find_kindle_volume_accepts_volume_named_kindle(tmp_path: Path):
    # No documents/ or system/, but literally named "Kindle".
    bare = tmp_path / "somedir"
    bare.mkdir()
    volumes = [_volume(bare, name="Kindle")]
    assert find_kindle_volume(volumes) is not None


def test_non_kindle_volume_is_rejected(tmp_path: Path):
    other = tmp_path / "USB STICK"
    (other / "Photos").mkdir(parents=True)
    (other / "notes.txt").write_text("hello")
    volumes = [_volume(other)]
    assert find_kindle_volume(volumes) is None
    assert is_kindle_volume(volumes[0]) is False


def test_read_device_info_parses_firmware_and_counts(fake_kindle_volume: Path):
    info = read_device_info(fake_kindle_volume)
    assert info.firmware == "Kindle 5.16.2.1.1 (3823680002)"
    # azw3 + mobi + pdf + nested txt = 4 ebook files; cover.jpg excluded.
    assert info.book_count == 4
    assert info.has_clippings is True
    assert info.has_vocab_db is True
    assert info.volume_path == fake_kindle_volume


def test_read_device_info_handles_missing_files(tmp_path: Path):
    # documents/ + system/ exist (so it's a Kindle) but nothing else.
    root = tmp_path / "KINDLE"
    (root / "documents").mkdir(parents=True)
    (root / "system").mkdir(parents=True)
    info = read_device_info(root)
    assert info.firmware is None
    assert info.book_count == 0
    assert info.has_clippings is False
    assert info.has_vocab_db is False
    # Model still resolves to the safe fallback.
    assert info.model_guess == "Kindle (unknown model)"


def test_guess_model_uses_known_product_id():
    pid = next(iter(KNOWN_AMAZON_PRODUCT_IDS))
    device = UsbDevice(
        name="Amazon Kindle",
        vendor_id=0x1949,
        product_id=pid,
        vendor_name="Amazon",
        serial=None,
        is_mass_storage=True,
    )
    assert guess_model(device, None) == KNOWN_AMAZON_PRODUCT_IDS[pid]


def test_guess_model_falls_back_to_unknown():
    device = UsbDevice(
        name="Amazon Kindle",
        vendor_id=0x1949,
        product_id=0xDEAD,  # not in the table
        vendor_name="Amazon",
        serial=None,
        is_mass_storage=True,
    )
    assert guess_model(device, None) == "Kindle (unknown model)"
    # Firmware keyword hint still works without a USB device.
    assert guess_model(None, "Kindle Scribe 5.16") == "Kindle Scribe"
