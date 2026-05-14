"""The diagnostic checks.

Each check is a function returning a :class:`CheckResult`. ``run_all_checks``
runs them in dependency order, threading shared probe results through so we
don't re-shell-out for every check.

Every check is defensive: any exception becomes a ``fail`` (or ``skip``)
result rather than a crash.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from kindle_doctor import calibre_probe, platform_probe
from kindle_doctor.kindle_detect import find_kindle_volume, read_device_info
from kindle_doctor.platform_probe import (
    AMAZON_VENDOR_ID,
    MountedVolume,
    UsbDevice,
)

Status = Literal["pass", "warn", "fail", "skip"]

# Free-space warning threshold.
_LOW_SPACE_BYTES = 100 * 1024 * 1024  # 100 MB


@dataclass
class CheckResult:
    """The outcome of a single diagnostic check."""

    id: str
    title: str
    status: Status
    detail: str
    fix: str | None  # actionable fix; None when status == "pass"


@dataclass
class _Context:
    """Shared probe results, gathered once and threaded through the checks."""

    usb_devices: list[UsbDevice]
    volumes: list[MountedVolume]
    amazon_usb: UsbDevice | None
    kindle_volume: MountedVolume | None
    calibre_version: str | None


def _amazon_device(devices: list[UsbDevice]) -> UsbDevice | None:
    for dev in devices:
        if dev.vendor_id == AMAZON_VENDOR_ID:
            return dev
    return None


def _gather_context() -> _Context:
    """Run every probe once. All probes already degrade gracefully."""
    usb_devices = platform_probe.list_usb_devices()
    volumes = platform_probe.list_mounted_volumes()
    return _Context(
        usb_devices=usb_devices,
        volumes=volumes,
        amazon_usb=_amazon_device(usb_devices),
        kindle_volume=find_kindle_volume(volumes),
        calibre_version=calibre_probe.calibre_version(),
    )


def _skip(id: str, title: str, reason: str) -> CheckResult:
    return CheckResult(id=id, title=title, status="skip", detail=reason, fix=None)


# --------------------------------------------------------------------------
# Individual checks
# --------------------------------------------------------------------------
def check_usb_enumeration(ctx: _Context) -> CheckResult:
    """1. Is any Amazon-vendor USB device present?"""
    id_, title = "usb_enumeration", "Kindle present on USB"
    try:
        if ctx.amazon_usb is not None:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail=(
                    f"Found Amazon USB device: {ctx.amazon_usb.name} "
                    f"(VID 0x{AMAZON_VENDOR_ID:04x})"
                ),
                fix=None,
            )
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail="No Amazon-vendor USB device found.",
            fix=(
                "No Kindle detected on USB. Fixes: (1) try a different cable "
                "— many cables are charge-only and carry no data; (2) unlock "
                "the Kindle and check for a 'USB Drive Mode' prompt; (3) try "
                "another USB port; (4) some newer Kindles (Paperwhite 11th "
                "gen+, Scribe, Colorsoft) don't expose USB mass storage at "
                "all."
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"USB enumeration failed: {exc}",
            fix="Could not enumerate USB devices. Re-run with --verbose.",
        )


def check_usb_is_mass_storage(ctx: _Context) -> CheckResult:
    """2. If a Kindle USB device is present, is it mass-storage capable?"""
    id_, title = "usb_is_mass_storage", "Kindle in USB mass-storage mode"
    try:
        if ctx.amazon_usb is None:
            return _skip(
                id_, title, "Skipped — no Amazon USB device detected."
            )
        if ctx.amazon_usb.is_mass_storage:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail="Kindle exposes a USB mass-storage interface.",
                fix=None,
            )
        return CheckResult(
            id=id_,
            title=title,
            status="warn",
            detail="Kindle USB device is present but not mass-storage capable.",
            fix=(
                "Kindle is connected but not in mass-storage mode. This "
                "usually means a charge-only cable, or a newer model that "
                "doesn't support USB drive mode. Try a known-good data cable "
                "first."
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"Mass-storage check failed: {exc}",
            fix="Could not determine USB interface class.",
        )


def check_volume_mounted(ctx: _Context) -> CheckResult:
    """3. Is a Kindle volume mounted?"""
    id_, title = "volume_mounted", "Kindle volume mounted"
    try:
        if ctx.amazon_usb is None:
            return _skip(
                id_, title, "Skipped — no Kindle detected on USB."
            )
        if ctx.kindle_volume is not None:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail=f"Kindle volume mounted at {ctx.kindle_volume.path}",
                fix=None,
            )
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail="Kindle USB device present but no Kindle volume is mounted.",
            fix=(
                "No Kindle volume found. Confirm the USB checks above pass "
                "(checks 1-2): a charge-only cable or a model without USB "
                "drive mode will connect but never mount. On the Kindle, "
                "accept any 'USB Drive Mode' prompt; on the host, check that "
                "automounting isn't disabled."
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"Volume check failed: {exc}",
            fix="Could not enumerate mounted volumes.",
        )


def check_device_readable(ctx: _Context) -> CheckResult:
    """4. Can we read system/version.txt and list documents/?"""
    id_, title = "device_readable", "Kindle filesystem readable"
    try:
        if ctx.kindle_volume is None:
            return _skip(
                id_, title, "Skipped — no Kindle volume mounted."
            )
        info = read_device_info(ctx.kindle_volume.path)
        readable_firmware = info.firmware is not None
        documents = ctx.kindle_volume.path
        # read_device_info already walked documents/; a positive book_count or
        # a present (even if empty) documents dir both count as readable.
        documents_listed = True
        try:
            for child in documents.iterdir():
                if child.name.lower() == "documents":
                    list(child.iterdir())
                    break
        except OSError:
            documents_listed = False

        if readable_firmware and documents_listed:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail=(
                    f"Read firmware ({info.firmware}) and listed "
                    f"documents/ ({info.book_count} ebook file(s))."
                ),
                fix=None,
            )
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=(
                "Kindle volume is mounted but its contents could not be read "
                f"(firmware readable: {readable_firmware}, documents/ "
                f"listable: {documents_listed})."
            ),
            fix=(
                "The volume mounted but isn't readable. Try: unmount and "
                "remount the Kindle; check filesystem permissions; on Linux "
                "confirm your user can read removable media; the device's "
                "FAT filesystem may need a repair from the Kindle itself "
                "(Settings - restart)."
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"Readability check failed: {exc}",
            fix="Could not read the Kindle filesystem.",
        )


def check_disk_space(ctx: _Context) -> CheckResult:
    """5. Warn if Kindle free space < 100 MB."""
    id_, title = "disk_space", "Kindle has free space"
    try:
        if ctx.kindle_volume is None:
            return _skip(
                id_, title, "Skipped — no Kindle volume mounted."
            )
        free = ctx.kindle_volume.free_bytes
        if free is None:
            return CheckResult(
                id=id_,
                title=title,
                status="warn",
                detail="Could not determine free space on the Kindle volume.",
                fix=(
                    "Free space could not be read. If syncing fails, check "
                    "available storage in the Kindle's own Settings."
                ),
            )
        free_mb = free / (1024 * 1024)
        if free < _LOW_SPACE_BYTES:
            return CheckResult(
                id=id_,
                title=title,
                status="warn",
                detail=f"Only {free_mb:.0f} MB free on the Kindle.",
                fix=(
                    "Kindle storage is nearly full. Remove unused books or "
                    "move them to the cloud; large PDFs and audiobooks are "
                    "the usual culprits."
                ),
            )
        return CheckResult(
            id=id_,
            title=title,
            status="pass",
            detail=f"{free_mb:.0f} MB free on the Kindle.",
            fix=None,
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"Disk-space check failed: {exc}",
            fix="Could not compute free space.",
        )


def check_clippings_present(ctx: _Context) -> CheckResult:
    """6. Is My Clippings.txt present?"""
    id_, title = "clippings_present", "My Clippings.txt present"
    try:
        if ctx.kindle_volume is None:
            return _skip(
                id_, title, "Skipped — no Kindle volume mounted."
            )
        info = read_device_info(ctx.kindle_volume.path)
        if info.has_clippings:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail="Found documents/My Clippings.txt.",
                fix=None,
            )
        return CheckResult(
            id=id_,
            title=title,
            status="warn",
            detail="No My Clippings.txt on the device.",
            fix=(
                "No My Clippings.txt found — you have no highlights yet, or "
                "they're stored only in the cloud."
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"Clippings check failed: {exc}",
            fix="Could not inspect the documents/ folder.",
        )


def check_calibre_installed(ctx: _Context) -> CheckResult:
    """7. Is Calibre installed?"""
    id_, title = "calibre_installed", "Calibre installed"
    try:
        if ctx.calibre_version is not None:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail=f"Calibre {ctx.calibre_version} detected.",
                fix=None,
            )
        return CheckResult(
            id=id_,
            title=title,
            status="warn",
            detail="Calibre was not found on PATH.",
            fix=(
                "Calibre not found. Install from https://calibre-ebook.com "
                "to convert/manage books."
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"Calibre check failed: {exc}",
            fix="Could not probe for Calibre.",
        )


def check_dedrm_plugin(ctx: _Context) -> CheckResult:
    """8. Is the DeDRM plugin installed in Calibre?"""
    id_, title = "dedrm_plugin", "DeDRM plugin installed"
    try:
        if ctx.calibre_version is None:
            return _skip(
                id_, title, "Skipped — Calibre is not installed."
            )
        info = calibre_probe.dedrm_plugin_info()
        if info is not None:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail=f"DeDRM plugin found: {info.version} ({info.path}).",
                fix=None,
            )
        return CheckResult(
            id=id_,
            title=title,
            status="warn",
            detail="No DeDRM plugin found in Calibre's plugins directory.",
            fix=(
                "DeDRM plugin not installed in Calibre. (Only needed if you "
                "convert purchased books you own.)"
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"DeDRM check failed: {exc}",
            fix="Could not inspect Calibre's plugins directory.",
        )


def check_kindle_app_compatibility(ctx: _Context) -> CheckResult:
    """9. macOS only: is an installed Kindle for Mac DeDRM-compatible?"""
    id_, title = "kindle_app_compatibility", "Kindle for Mac DeDRM-compatible"
    try:
        if not platform_probe.is_macos():
            return _skip(id_, title, "Skipped — not macOS.")
        info = calibre_probe.kindle_for_mac_info()
        if info is None:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail="Kindle for Mac is not installed (nothing to flag).",
                fix=None,
            )
        if info.is_dedrm_compatible:
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail=(
                    f"Kindle for Mac v{info.version} is DeDRM-compatible "
                    "(<= 1.40)."
                ),
                fix=None,
            )
        return CheckResult(
            id=id_,
            title=title,
            status="warn",
            detail=(
                f"Kindle for Mac v{info.version} uses hardened DRM "
                "(version >= 2.0)."
            ),
            fix=(
                f"Kindle for Mac v{info.version} is installed. Versions >=2.0 "
                "use hardened DRM. The older Kindle Classic (<=1.40) is "
                "needed if you rely on DeDRM."
            ),
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"Kindle for Mac check failed: {exc}",
            fix="Could not read /Applications/Kindle.app.",
        )


def check_python_platform_supported(ctx: _Context) -> CheckResult:
    """10. Is the host OS supported?"""
    id_, title = "python_platform_supported", "Host platform supported"
    try:
        if platform_probe.is_macos() or platform_probe.is_linux():
            return CheckResult(
                id=id_,
                title=title,
                status="pass",
                detail="Running on a fully supported platform (macOS/Linux).",
                fix=None,
            )
        if platform_probe.is_windows():
            return CheckResult(
                id=id_,
                title=title,
                status="warn",
                detail="Running on Windows.",
                fix=(
                    "Windows support is experimental. USB and volume "
                    "detection may be incomplete; use macOS or Linux for "
                    "full diagnostics."
                ),
            )
        return CheckResult(
            id=id_,
            title=title,
            status="warn",
            detail=f"Unrecognised platform: {platform_probe.__name__}.",
            fix="This OS is not officially supported.",
        )
    except Exception as exc:  # pragma: no cover - defensive
        return CheckResult(
            id=id_,
            title=title,
            status="fail",
            detail=f"Platform check failed: {exc}",
            fix=None,
        )


# Ordered registry: (id, description, function).
CHECK_REGISTRY: list[tuple[str, str, object]] = [
    (
        "usb_enumeration",
        "Is any Amazon-vendor USB device present?",
        check_usb_enumeration,
    ),
    (
        "usb_is_mass_storage",
        "Is the connected Kindle in USB mass-storage mode?",
        check_usb_is_mass_storage,
    ),
    (
        "volume_mounted",
        "Is a Kindle volume mounted on the host?",
        check_volume_mounted,
    ),
    (
        "device_readable",
        "Can the Kindle's filesystem (system/, documents/) be read?",
        check_device_readable,
    ),
    (
        "disk_space",
        "Does the Kindle have at least 100 MB free?",
        check_disk_space,
    ),
    (
        "clippings_present",
        "Is documents/My Clippings.txt present?",
        check_clippings_present,
    ),
    (
        "calibre_installed",
        "Is Calibre installed and on PATH?",
        check_calibre_installed,
    ),
    (
        "dedrm_plugin",
        "Is the DeDRM plugin installed in Calibre?",
        check_dedrm_plugin,
    ),
    (
        "kindle_app_compatibility",
        "Is the installed Kindle for Mac app DeDRM-compatible? (macOS only)",
        check_kindle_app_compatibility,
    ),
    (
        "python_platform_supported",
        "Is the host operating system supported?",
        check_python_platform_supported,
    ),
]


def list_checks() -> list[tuple[str, str]]:
    """Return ``(id, description)`` for every registered check."""
    return [(cid, desc) for cid, desc, _ in CHECK_REGISTRY]


def run_all_checks() -> list[CheckResult]:
    """Gather probe context once, then run every check in dependency order."""
    ctx = _gather_context()
    results: list[CheckResult] = []
    for _cid, _desc, func in CHECK_REGISTRY:
        try:
            results.append(func(ctx))  # type: ignore[operator]
        except Exception as exc:  # pragma: no cover - last-resort guard
            results.append(
                CheckResult(
                    id=_cid,
                    title=_cid,
                    status="fail",
                    detail=f"Check crashed unexpectedly: {exc}",
                    fix="This is a bug in kindle-doctor; please report it.",
                )
            )
    return results
