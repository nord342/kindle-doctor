"""Detect Calibre, the DeDRM plugin, and Kindle for Mac.

All read-only. We never touch Calibre's config — we only inspect it.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from kindle_doctor import platform_probe
from kindle_doctor.platform_probe import command_exists, is_macos, read_plist


@dataclass
class DedrmInfo:
    """The DeDRM Calibre plugin, if installed."""

    path: Path
    version: str


@dataclass
class KindleAppInfo:
    """Kindle for Mac desktop application, if installed."""

    version: str
    is_dedrm_compatible: bool


def calibre_version() -> str | None:
    """Return Calibre's version string, or ``None`` if Calibre isn't found."""
    if not command_exists("calibre"):
        return None
    out = platform_probe._run(["calibre", "--version"])
    if not out:
        return None
    # Output looks like: "calibre (calibre 7.6)" or "calibre 7.6".
    m = re.search(r"(\d+\.\d+(?:\.\d+)*)", out)
    if m:
        return m.group(1)
    return out.strip() or None


def calibre_config_dir() -> Path | None:
    """Return Calibre's config directory for the current OS.

    Returns the conventional path even if it doesn't exist yet — callers
    decide what an absent directory means.
    """
    h = platform_probe.home()
    if is_macos():
        return h / "Library" / "Preferences" / "calibre"
    if platform_probe.is_linux():
        return h / ".config" / "calibre"
    return None


def _version_from_zip(zip_path: Path) -> str | None:
    """Best-effort: pull a version string out of a DeDRM plugin zip."""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            # 1. plugin-import-name-*.txt — name only marks the import name,
            #    but its presence confirms a real plugin; check __init__.py
            #    first for an actual version.
            for name in names:
                if name == "__init__.py" or name.endswith("/__init__.py"):
                    try:
                        text = zf.read(name).decode("utf-8", errors="replace")
                    except (OSError, KeyError):
                        continue
                    version = _parse_plugin_version(text)
                    if version:
                        return version
            # 2. A standalone version file, if present.
            for name in names:
                base = name.rsplit("/", 1)[-1].lower()
                if base in ("version.txt", "plugin_version.txt"):
                    try:
                        text = zf.read(name).decode(
                            "utf-8", errors="replace"
                        )
                    except (OSError, KeyError):
                        continue
                    m = re.search(r"\d+(?:\.\d+)+", text)
                    if m:
                        return m.group(0)
    except (zipfile.BadZipFile, OSError):
        return None
    return None


def _parse_plugin_version(text: str) -> str | None:
    """Parse ``PLUGIN_VERSION = (7, 2, 1)`` (or a string form) from source."""
    # Tuple form.
    m = re.search(
        r"PLUGIN_VERSION\s*=\s*\(\s*([\d\s,]+?)\s*\)", text
    )
    if m:
        parts = [p.strip() for p in m.group(1).split(",") if p.strip()]
        if parts:
            return ".".join(parts)
    # String form.
    m = re.search(
        r"""PLUGIN_VERSION\s*=\s*['"]([\d.]+)['"]""", text
    )
    if m:
        return m.group(1)
    # __version__ fallback.
    m = re.search(
        r"""__version__\s*=\s*['"]([\d.]+)['"]""", text
    )
    if m:
        return m.group(1)
    return None


def dedrm_plugin_info() -> DedrmInfo | None:
    """Look for the DeDRM plugin in Calibre's plugins directory.

    Returns ``None`` if Calibre's config dir is unknown / absent or no plugin
    zip is found.
    """
    config_dir = calibre_config_dir()
    if config_dir is None:
        return None
    plugins_dir = config_dir / "plugins"
    try:
        if not plugins_dir.is_dir():
            return None
        candidates = list(plugins_dir.iterdir())
    except OSError:
        return None

    for candidate in candidates:
        name = candidate.name.lower()
        if name in ("dedrm.zip", "dedrm_plugin.zip"):
            version = _version_from_zip(candidate)
            return DedrmInfo(
                path=candidate,
                version=version or "installed (version unknown)",
            )
    return None


def _kindle_app_info_path() -> Path:
    return Path("/Applications/Kindle.app/Contents/Info.plist")


def _is_dedrm_compatible(version: str) -> bool:
    """Kindle for Mac >= 2.0 uses hardened DRM and is NOT DeDRM-compatible.

    Versions <= 1.40 (the "Kindle Classic" era) are compatible.
    """
    try:
        major = int(version.split(".")[0])
    except (ValueError, IndexError):
        # Unknown — assume the safer "incompatible" so we still warn the user.
        return False
    return major < 2


def kindle_for_mac_info() -> KindleAppInfo | None:
    """Return Kindle for Mac's version + DeDRM compatibility (macOS only)."""
    if not is_macos():
        return None
    plist_path = _kindle_app_info_path()
    try:
        if not plist_path.is_file():
            return None
    except OSError:
        return None
    data = read_plist(plist_path)
    if not data:
        return None
    version = (
        data.get("CFBundleShortVersionString")
        or data.get("CFBundleVersion")
        or ""
    )
    version = str(version).strip()
    if not version:
        return None
    return KindleAppInfo(
        version=version,
        is_dedrm_compatible=_is_dedrm_compatible(version),
    )
