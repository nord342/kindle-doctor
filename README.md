# kindle-doctor

**Diagnose why your Kindle won't connect — in one command.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![tests](https://github.com/nord342/kindle-doctor/actions/workflows/test.yml/badge.svg)](https://github.com/nord342/kindle-doctor/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![PyPI](https://img.shields.io/badge/PyPI-not%20yet%20published-lightgrey.svg)](#install)

`kindle-doctor` is `brew doctor`, for your Kindle. It runs a battery of read-only
checks — USB enumeration, mass-storage mode, volume mounting, filesystem
readability, free space, Calibre/DeDRM setup — and tells you, in plain English,
**exactly what's wrong and how to fix it**.

No writes to your device. No network calls. Ever.

---

## Hero

```console
$ kindle-doctor check

  ┃    Check                              Detail
 ─╋────────────────────────────────────────────────────────────────────────────
  ┃ ✗  Kindle present on USB              No Amazon-vendor USB device found.
  ┃ ·  Kindle in USB mass-storage mode    Skipped — no Amazon USB device detected.
  ┃ ·  Kindle volume mounted              Skipped — no Kindle detected on USB.
  ┃ ·  Kindle filesystem readable         Skipped — no Kindle volume mounted.
  ┃ ·  Kindle has free space              Skipped — no Kindle volume mounted.
  ┃ ·  My Clippings.txt present           Skipped — no Kindle volume mounted.
  ┃ ⚠  Calibre installed                  Calibre was not found on PATH.
  ┃ ·  DeDRM plugin installed             Skipped — Calibre is not installed.
  ┃ ✓  Kindle for Mac DeDRM-compatible    Kindle for Mac is not installed.
  ┃ ✓  Host platform supported            Running on a fully supported platform.

  ✗ Kindle present on USB
    Fix: No Kindle detected on USB. Fixes: (1) try a different cable — many
         cables are charge-only and carry no data; (2) unlock the Kindle and
         check for a 'USB Drive Mode' prompt; (3) try another USB port; (4) some
         newer Kindles (Paperwhite 11th gen+, Scribe, Colorsoft) don't expose
         USB mass storage at all.

  ⚠ Calibre installed
    Fix: Calibre not found. Install from https://calibre-ebook.com to
         convert/manage books.

2 passed · 1 warning · 1 failed · 6 skipped
```

`check` exits `0` when everything is green, `1` when any check fails — so you can
wire it into scripts.

---

## Why?

- **Kindle troubleshooting advice is scattered** across a decade of forum posts,
  half of them out of date and contradicting each other.
- **The failure modes are knowable and detectable** — a charge-only cable, a
  device that never mounted, a filesystem you can't read, a model that simply
  doesn't do USB drive mode. A program can check all of these in a second.
- **You shouldn't have to guess** whether it's your cable, your port, your OS,
  or your Kindle. `kindle-doctor` tells you which one, and what to do about it.

---

## Install

`kindle-doctor` is **not yet on PyPI**. For now, install from source.

```bash
# Recommended once published — isolated, always-on-PATH:
pipx install kindle-doctor          # (not yet on PyPI)

# Or with pip:
pip install kindle-doctor           # (not yet on PyPI)

# From source (works today):
git clone https://github.com/nord342/kindle-doctor
cd kindle-doctor
pip install -e .
```

---

## Usage

```bash
kindle-doctor check [--json] [--verbose]   # run full diagnostic
kindle-doctor info  [--json]               # dump detected device info
kindle-doctor watch [--timeout SECONDS]    # wait for a Kindle, then check
kindle-doctor list-checks                  # list every check + description
```

### `check`

Runs all ten checks and prints a table with a `Fix:` line under every warning or
failure. See the [Hero](#hero) above. Add `--json` for machine-readable output:

```console
$ kindle-doctor check --json
[
  {
    "id": "usb_enumeration",
    "title": "Kindle present on USB",
    "status": "fail",
    "detail": "No Amazon-vendor USB device found.",
    "fix": "No Kindle detected on USB. Fixes: (1) try a different cable ..."
  },
  ...
]
```

### `info`

```console
$ kindle-doctor info
        Detected Kindle
┌──────────────────┬───────────────────────────────┐
│ Volume path      │ /Volumes/Kindle               │
│ Model (guess)    │ Kindle Paperwhite             │
│ Firmware         │ Kindle 5.16.2.1.1 (3823680002)│
│ Books on device  │ 142                           │
│ My Clippings.txt │ yes                           │
│ Vocabulary DB    │ yes                           │
│ Total space      │ 7600 MB                       │
│ Free space       │ 5100 MB                       │
│ Serial           │ not detected                  │
└──────────────────┴───────────────────────────────┘
```

### `watch`

Polls every 2 seconds until a Kindle volume appears, then runs `check`
automatically. Handy when you're testing cables:

```console
$ kindle-doctor watch --timeout 60
Waiting up to 60s for a Kindle to connect…
Kindle detected. Running checks…
...
```

---

## What it checks

| Check ID                    | What it verifies                                              | Platforms      |
| --------------------------- | ------------------------------------------------------------- | -------------- |
| `usb_enumeration`           | An Amazon-vendor (`0x1949`) USB device is present             | macOS, Linux   |
| `usb_is_mass_storage`       | The connected Kindle exposes a USB mass-storage interface     | macOS, Linux   |
| `volume_mounted`            | A Kindle volume is mounted on the host                        | macOS, Linux   |
| `device_readable`           | `system/` and `documents/` can actually be read               | macOS, Linux   |
| `disk_space`                | The Kindle has at least 100 MB free                           | macOS, Linux   |
| `clippings_present`         | `documents/My Clippings.txt` exists                           | macOS, Linux   |
| `calibre_installed`         | Calibre is installed and on `PATH`                            | macOS, Linux   |
| `dedrm_plugin`              | The DeDRM plugin is installed in Calibre                      | macOS, Linux   |
| `kindle_app_compatibility`  | Installed Kindle for Mac is DeDRM-compatible (≤ 1.40)         | macOS only     |
| `python_platform_supported` | The host OS is supported                                      | all            |

Run `kindle-doctor list-checks` for the live list.

---

## Supported platforms

- **macOS** — fully supported. USB enumeration via `system_profiler`, volumes
  via `/Volumes`.
- **Linux** — fully supported. USB via `lsusb` (falls back to `/sys/bus/usb`),
  volumes via `/proc/mounts` (`/media`, `/mnt`, `/run/media`).
- **Windows** — experimental. `kindle-doctor` runs, but USB and volume detection
  are incomplete. Use macOS or Linux for full diagnostics.

---

## The #1 fix nobody mentions

If your Kindle "won't connect," the single most common cause is a
**charge-only USB cable**. Many cables — especially the ones bundled with other
gadgets — have no data lines at all. The Kindle charges, the screen says it's
charging, and the computer never sees a thing. **Try a known-good data cable
before anything else.**

The second most common cause: **newer Kindles don't do USB drive mode at all.**
The Paperwhite (11th gen and later), Scribe, and Colorsoft dropped USB mass
storage. No cable will make them mount as a drive — you have to use
Send-to-Kindle or an app-based workflow instead. `kindle-doctor` will tell you
when this is what you're hitting.

---

## FAQ

**Does this modify my Kindle?**
No. `kindle-doctor` is read-only diagnostics. It never writes to the device, and
it never touches Calibre's configuration.

**Does it remove DRM?**
No. It only *detects* whether Calibre and the DeDRM plugin are installed, so it
can tell you whether your own setup is complete. It does not remove, bypass, or
circumvent DRM.

**My newer Kindle isn't detected even with a good cable.**
Some recent models (Paperwhite 11th gen+, Scribe, Colorsoft) dropped USB
mass-storage mode entirely. There's no fix on the host side — use the
Send-to-Kindle service or the app-based workflow instead.

**Does it phone home?**
No. There are zero network calls anywhere in `kindle-doctor`, by design. It only
shells out to local diagnostic tools (`system_profiler`, `lsusb`, `mount`,
`diskutil`) and reads local files.

---

## Part of a trilogy

`kindle-doctor` is the third tool in a Kindle trilogy by
[nord342](https://github.com/nord342):

- **[kindle-doctor](https://github.com/nord342/kindle-doctor)** (this) — fix
  connection problems.
- **[kindle-archive](https://github.com/nord342/kindle-archive)** — export your
  Kindle data.
- **[rekindle](https://github.com/nord342/rekindle)** — daily highlight review.

---

## Contributing

Issues and pull requests welcome. The codebase is stdlib-first and
fully type-hinted; all OS-specific behaviour lives behind clean functions in
`platform_probe.py`. Tests mock every subprocess call and filesystem
interaction — `pytest` passes with no Kindle and no Calibre present:

```bash
pip install -e .[dev]
pytest -v
```

---

## License

MIT © 2026 nord342. See [LICENSE](LICENSE).
