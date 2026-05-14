"""Kindle volume detection and on-device info parsing.

Everything here is read-only. We never write to the device.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kindle_doctor.platform_probe import MountedVolume, UsbDevice

# Ebook file extensions counted under documents/.
EBOOK_EXTENSIONS = {
    ".azw",
    ".azw3",
    ".mobi",
    ".pdf",
    ".txt",
    ".prc",
    ".kfx",
}

# Known Amazon USB product IDs -> model names.
#
# NOTE: these PIDs are approximate / community-sourced. Amazon does not
# publish an authoritative list, and several generations reuse PIDs or change
# them across firmware. Treat this as a best-effort hint only; when a PID is
# unrecognised we fall back to "Kindle (unknown model)".
KNOWN_AMAZON_PRODUCT_IDS: dict[int, str] = {
    0x0001: "Kindle (1st gen)",
    0x0002: "Kindle 2",
    0x0004: "Kindle DX",
    0x0006: "Kindle (Keyboard / 3rd gen)",
    0x0007: "Kindle 4 / Touch",
    0x000A: "Kindle Paperwhite (1st/2nd gen)",
    0x9981: "Kindle Paperwhite",
    0x0324: "Kindle Fire (tablet)",
    0x0151: "Kindle Voyage",
    0x0201: "Kindle Oasis",
}


@dataclass
class KindleDeviceInfo:
    """Everything we could learn about a connected Kindle volume."""

    volume_path: Path
    firmware: str | None
    model_guess: str
    book_count: int
    has_clippings: bool
    has_vocab_db: bool
    total_bytes: int | None
    free_bytes: int | None
    serial: str | None


def _has_subdir(volume_path: Path, name: str) -> bool:
    """Case-insensitive check for a sub-directory called ``name``."""
    try:
        for child in volume_path.iterdir():
            if child.name.lower() == name.lower() and child.is_dir():
                return True
    except OSError:
        return False
    return False


def is_kindle_volume(volume: MountedVolume) -> bool:
    """A Kindle volume has both ``documents/`` and ``system/`` — or is named 'Kindle'."""
    try:
        if volume.name.strip().lower() == "kindle":
            return True
        return _has_subdir(volume.path, "documents") and _has_subdir(
            volume.path, "system"
        )
    except Exception:
        return False


def find_kindle_volume(volumes: list[MountedVolume]) -> MountedVolume | None:
    """Return the first volume that looks like a Kindle, or ``None``."""
    for volume in volumes:
        if is_kindle_volume(volume):
            return volume
    return None


def _find_child_ci(parent: Path, name: str) -> Path | None:
    """Find a child of ``parent`` matching ``name`` case-insensitively."""
    try:
        for child in parent.iterdir():
            if child.name.lower() == name.lower():
                return child
    except OSError:
        return None
    return None


def _resolve_path_ci(base: Path, *parts: str) -> Path | None:
    """Resolve a path under ``base`` segment by segment, case-insensitively."""
    current = base
    for part in parts:
        nxt = _find_child_ci(current, part)
        if nxt is None:
            return None
        current = nxt
    return current


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def _count_books(documents_dir: Path) -> int:
    count = 0
    try:
        for path in documents_dir.rglob("*"):
            try:
                if path.is_file() and path.suffix.lower() in EBOOK_EXTENSIONS:
                    count += 1
            except OSError:
                continue
    except OSError:
        return count
    return count


def read_device_info(volume_path: Path) -> KindleDeviceInfo:
    """Parse on-device files for a Kindle mounted at ``volume_path``.

    Defensive: missing files simply leave the corresponding field empty.
    """
    volume_path = Path(volume_path)

    firmware: str | None = None
    version_file = _resolve_path_ci(volume_path, "system", "version.txt")
    if version_file is not None:
        firmware = _read_text(version_file)

    documents_dir = _find_child_ci(volume_path, "documents")
    book_count = 0
    has_clippings = False
    if documents_dir is not None:
        book_count = _count_books(documents_dir)
        clippings = _find_child_ci(documents_dir, "My Clippings.txt")
        has_clippings = clippings is not None and clippings.is_file()

    has_vocab_db = (
        _resolve_path_ci(volume_path, "system", "vocabulary", "vocab.db")
        is not None
    )

    # reader.pref is parsed only to confirm readability; its contents are not
    # surfaced. Absence is fine.
    _resolve_path_ci(
        volume_path,
        "system",
        "com.amazon.ebook.booklet.reader",
        "reader.pref",
    )

    # Serial: Amazon stores it in hidden files that vary by model and are not
    # reliably parseable read-only. Best-effort only — left None here.
    serial: str | None = None

    total_bytes: int | None = None
    free_bytes: int | None = None
    try:
        import shutil

        usage = shutil.disk_usage(volume_path)
        total_bytes, free_bytes = usage.total, usage.free
    except OSError:
        pass

    return KindleDeviceInfo(
        volume_path=volume_path,
        firmware=firmware,
        model_guess=guess_model(None, firmware),
        book_count=book_count,
        has_clippings=has_clippings,
        has_vocab_db=has_vocab_db,
        total_bytes=total_bytes,
        free_bytes=free_bytes,
        serial=serial,
    )


def guess_model(usb_device: UsbDevice | None, firmware: str | None) -> str:
    """Best-effort model name from the USB product ID and/or firmware string.

    PIDs are approximate (see ``KNOWN_AMAZON_PRODUCT_IDS``). Returns
    ``"Kindle (unknown model)"`` when nothing matches.
    """
    if usb_device is not None and usb_device.product_id is not None:
        model = KNOWN_AMAZON_PRODUCT_IDS.get(usb_device.product_id)
        if model:
            return model

    # Firmware strings sometimes embed a model hint, e.g. "Kindle 5.16.2.1.1".
    if firmware:
        lowered = firmware.lower()
        for keyword, label in (
            ("paperwhite", "Kindle Paperwhite"),
            ("voyage", "Kindle Voyage"),
            ("oasis", "Kindle Oasis"),
            ("scribe", "Kindle Scribe"),
            ("colorsoft", "Kindle Colorsoft"),
        ):
            if keyword in lowered:
                return label

    return "Kindle (unknown model)"
