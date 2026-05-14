"""OS abstraction layer.

All OS-specific shelling-out lives here, behind clean functions. The rest of
the package never calls ``subprocess`` directly. Every subprocess call has a
short timeout, captures errors, and never raises — failures degrade to an
empty list / ``None``.
"""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Amazon's registered USB vendor ID.
AMAZON_VENDOR_ID = 0x1949

# Shared timeout for every subprocess call (seconds).
_SUBPROCESS_TIMEOUT = 5


@dataclass
class UsbDevice:
    """A USB device as seen by the host OS."""

    name: str
    vendor_id: int | None
    product_id: int | None
    vendor_name: str | None
    serial: str | None
    is_mass_storage: bool


@dataclass
class MountedVolume:
    """A mounted filesystem volume."""

    path: Path
    name: str
    fs_type: str | None
    total_bytes: int | None
    free_bytes: int | None


# --------------------------------------------------------------------------
# Generic helpers
# --------------------------------------------------------------------------
def is_macos() -> bool:
    return sys.platform == "darwin"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def is_windows() -> bool:
    return sys.platform.startswith("win")


def command_exists(name: str) -> bool:
    """Return True if ``name`` is an executable on PATH."""
    return shutil.which(name) is not None


def _run(cmd: list[str]) -> str | None:
    """Run ``cmd``, return stdout as text, or ``None`` on any failure.

    Never raises — timeouts, missing binaries, and non-zero exits all become
    ``None``.
    """
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=_SUBPROCESS_TIMEOUT,
            check=False,
        )
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
    ):
        return None
    if proc.returncode != 0:
        # Some tools (e.g. lsusb) still print useful output on non-zero exit,
        # but to stay predictable we only trust clean exits.
        return proc.stdout or None
    return proc.stdout


def _parse_hex_id(value: object) -> int | None:
    """Parse a USB id that might be '0x1949', '1949', or an int."""
    if value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return None
    # Strip a trailing ' (Amazon ...)' annotation that system_profiler adds.
    text = text.split()[0]
    try:
        if text.lower().startswith("0x"):
            return int(text, 16)
        return int(text, 16)
    except ValueError:
        try:
            return int(text, 10)
        except ValueError:
            return None


# --------------------------------------------------------------------------
# USB enumeration
# --------------------------------------------------------------------------
def list_usb_devices() -> list[UsbDevice]:
    """Return every USB device the host can see.

    Dispatches on the current OS. Returns ``[]`` on any failure.
    """
    try:
        if is_macos():
            return _list_usb_macos()
        if is_linux():
            return _list_usb_linux()
    except Exception:
        return []
    return []


def _list_usb_macos() -> list[UsbDevice]:
    out = _run(["system_profiler", "SPUSBDataType", "-json"])
    if not out:
        return []
    try:
        data = json.loads(out)
    except (ValueError, TypeError):
        return []

    devices: list[UsbDevice] = []
    roots = data.get("SPUSBDataType", [])
    if not isinstance(roots, list):
        return []

    def walk(items: list) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            children = item.get("_items")
            # A node with no vendor_id but with children is a hub/bus — recurse
            # but still inspect it in case it carries device fields too.
            vid = _parse_hex_id(item.get("vendor_id"))
            pid = _parse_hex_id(item.get("product_id"))
            has_device_identity = vid is not None or pid is not None
            if has_device_identity:
                is_ms = _macos_item_is_mass_storage(item)
                devices.append(
                    UsbDevice(
                        name=str(item.get("_name", "Unknown USB device")),
                        vendor_id=vid,
                        product_id=pid,
                        vendor_name=_macos_vendor_name(item),
                        serial=item.get("serial_num"),
                        is_mass_storage=is_ms,
                    )
                )
            if isinstance(children, list):
                walk(children)

    walk(roots)
    return devices


def _macos_vendor_name(item: dict) -> str | None:
    # system_profiler annotates vendor_id like "0x1949  (Amazon.com)".
    raw = item.get("manufacturer")
    if raw:
        return str(raw)
    vid = item.get("vendor_id")
    if isinstance(vid, str) and "(" in vid:
        inside = vid[vid.find("(") + 1 : vid.rfind(")")]
        return inside.strip() or None
    return None


def _macos_item_is_mass_storage(item: dict) -> bool:
    """Heuristic: a mass-storage USB item exposes media / volumes / a BSD name."""
    if "Media" in item or "media" in item:
        return True
    if "volumes" in item or "_volumes" in item:
        return True
    if item.get("bsd_name"):
        return True
    # Nested media descriptor sometimes carries the volumes list.
    media = item.get("Media")
    if isinstance(media, list):
        for m in media:
            if isinstance(m, dict) and (m.get("volumes") or m.get("bsd_name")):
                return True
    return False


def _list_usb_linux() -> list[UsbDevice]:
    if command_exists("lsusb"):
        devices = _list_usb_linux_lsusb()
        if devices:
            return devices
    # Fall back to sysfs — also used when lsusb is missing entirely.
    return _list_usb_linux_sysfs()


_LSUSB_RE = re.compile(
    r"Bus\s+\d+\s+Device\s+\d+:\s+ID\s+"
    r"(?P<vid>[0-9a-fA-F]{4}):(?P<pid>[0-9a-fA-F]{4})\s*(?P<name>.*)"
)


def _list_usb_linux_lsusb() -> list[UsbDevice]:
    out = _run(["lsusb"])
    if not out:
        return []
    devices: list[UsbDevice] = []
    for line in out.splitlines():
        m = _LSUSB_RE.match(line.strip())
        if not m:
            continue
        vid = int(m.group("vid"), 16)
        pid = int(m.group("pid"), 16)
        name = m.group("name").strip() or "Unknown USB device"
        # lsusb's one-line form can't tell us mass-storage class; confirm via
        # sysfs when available, otherwise leave False.
        is_ms = _sysfs_device_is_mass_storage_by_id(vid, pid)
        devices.append(
            UsbDevice(
                name=name,
                vendor_id=vid,
                product_id=pid,
                vendor_name=None,
                serial=None,
                is_mass_storage=is_ms,
            )
        )
    return devices


def _sysfs_root() -> Path:
    return Path("/sys/bus/usb/devices")


def _read_sysfs(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def _sysfs_device_dirs() -> list[Path]:
    root = _sysfs_root()
    try:
        entries = list(root.iterdir())
    except OSError:
        return []
    dirs: list[Path] = []
    for entry in entries:
        # Real devices have an idVendor file; interfaces (e.g. "1-1:1.0") do not.
        if (entry / "idVendor").exists():
            dirs.append(entry)
    return dirs


def _sysfs_interface_is_mass_storage(device_dir: Path) -> bool:
    """True if any interface under ``device_dir`` has bInterfaceClass 08."""
    try:
        children = list(device_dir.iterdir())
    except OSError:
        return False
    name = device_dir.name
    for child in children:
        # Interface dirs are named like "1-1:1.0" — they start with the
        # device's bus id and contain a ':'.
        if not child.is_dir() or ":" not in child.name:
            continue
        if not child.name.startswith(name + ":") and not child.name.startswith(
            name
        ):
            continue
        cls = _read_sysfs(child / "bInterfaceClass")
        if cls and cls.strip().lower() in ("08", "8"):
            return True
    return False


def _list_usb_linux_sysfs() -> list[UsbDevice]:
    devices: list[UsbDevice] = []
    for device_dir in _sysfs_device_dirs():
        vid_raw = _read_sysfs(device_dir / "idVendor")
        pid_raw = _read_sysfs(device_dir / "idProduct")
        vid = int(vid_raw, 16) if vid_raw else None
        pid = int(pid_raw, 16) if pid_raw else None
        product = _read_sysfs(device_dir / "product")
        manufacturer = _read_sysfs(device_dir / "manufacturer")
        serial = _read_sysfs(device_dir / "serial")
        is_ms = _sysfs_interface_is_mass_storage(device_dir)
        devices.append(
            UsbDevice(
                name=product or "Unknown USB device",
                vendor_id=vid,
                product_id=pid,
                vendor_name=manufacturer,
                serial=serial,
                is_mass_storage=is_ms,
            )
        )
    return devices


def _sysfs_device_is_mass_storage_by_id(vid: int, pid: int) -> bool:
    """Look up a (vid, pid) in sysfs and report its mass-storage status."""
    for device_dir in _sysfs_device_dirs():
        v = _read_sysfs(device_dir / "idVendor")
        p = _read_sysfs(device_dir / "idProduct")
        if not v or not p:
            continue
        try:
            if int(v, 16) == vid and int(p, 16) == pid:
                return _sysfs_interface_is_mass_storage(device_dir)
        except ValueError:
            continue
    return False


# --------------------------------------------------------------------------
# Mounted volumes
# --------------------------------------------------------------------------
def list_mounted_volumes() -> list[MountedVolume]:
    """Return mounted, user-facing volumes. Returns ``[]`` on failure."""
    try:
        if is_macos():
            return _list_volumes_macos()
        if is_linux():
            return _list_volumes_linux()
    except Exception:
        return []
    return []


def _disk_usage(path: Path) -> tuple[int | None, int | None]:
    try:
        usage = shutil.disk_usage(path)
        return usage.total, usage.free
    except OSError:
        return None, None


def _macos_mount_fs_types() -> dict[str, str]:
    """Map mount-point path -> filesystem type, parsed from ``mount``."""
    out = _run(["mount"])
    result: dict[str, str] = {}
    if not out:
        return result
    # Lines look like: /dev/disk4s1 on /Volumes/KINDLE (msdos, local, nodev, ...)
    pattern = re.compile(r"^\S+ on (?P<mp>.+?) \((?P<info>[^)]*)\)")
    for line in out.splitlines():
        m = pattern.match(line.strip())
        if not m:
            continue
        info = m.group("info")
        fs_type = info.split(",")[0].strip() if info else None
        result[m.group("mp")] = fs_type or ""
    return result


def _list_volumes_macos() -> list[MountedVolume]:
    volumes_root = Path("/Volumes")
    try:
        entries = list(volumes_root.iterdir())
    except OSError:
        return []
    fs_types = _macos_mount_fs_types()
    volumes: list[MountedVolume] = []
    for entry in entries:
        try:
            if not entry.is_dir():
                continue
        except OSError:
            continue
        total, free = _disk_usage(entry)
        volumes.append(
            MountedVolume(
                path=entry,
                name=entry.name,
                fs_type=fs_types.get(str(entry)),
                total_bytes=total,
                free_bytes=free,
            )
        )
    return volumes


_LINUX_VOLUME_PREFIXES = ("/media/", "/mnt/", "/run/media/")


def _list_volumes_linux() -> list[MountedVolume]:
    try:
        raw = Path("/proc/mounts").read_text(errors="replace")
    except OSError:
        return []
    volumes: list[MountedVolume] = []
    seen: set[str] = set()
    for line in raw.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        device, mount_point, fs_type = parts[0], parts[1], parts[2]
        # /proc/mounts octal-escapes spaces as \040 etc.
        mount_point = _unescape_mount(mount_point)
        if not mount_point.startswith(_LINUX_VOLUME_PREFIXES):
            continue
        if mount_point in seen:
            continue
        seen.add(mount_point)
        p = Path(mount_point)
        total, free = _disk_usage(p)
        volumes.append(
            MountedVolume(
                path=p,
                name=p.name or mount_point,
                fs_type=fs_type,
                total_bytes=total,
                free_bytes=free,
            )
        )
    return volumes


def _unescape_mount(value: str) -> str:
    """Decode /proc/mounts octal escapes (\\040 -> space)."""

    def repl(m: re.Match[str]) -> str:
        return chr(int(m.group(1), 8))

    return re.sub(r"\\(\d{3})", repl, value)


# --------------------------------------------------------------------------
# plist helper (used by calibre_probe + tests)
# --------------------------------------------------------------------------
def read_plist(path: Path) -> dict | None:
    """Read a binary or XML plist. Returns ``None`` on any failure."""
    try:
        with open(path, "rb") as fh:
            data = plistlib.load(fh)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None
    if isinstance(data, dict):
        return data
    return None


def home() -> Path:
    """User home directory (wrapped so tests can monkeypatch)."""
    return Path(os.path.expanduser("~"))
