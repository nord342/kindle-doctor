"""The ``kindle-doctor`` command-line interface (typer)."""

from __future__ import annotations

import time

import typer
from rich.console import Console
from rich.table import Table

from kindle_doctor import __version__, platform_probe
from kindle_doctor.checks import list_checks, run_all_checks
from kindle_doctor.kindle_detect import find_kindle_volume, read_device_info
from kindle_doctor.report import exit_code, render_json, render_table

app = typer.Typer(
    name="kindle-doctor",
    help="Diagnose why your Kindle won't connect, mount, or sync.",
    add_completion=False,
    no_args_is_help=True,
)

_console = Console()
_err_console = Console(stderr=True)


def _version_callback(value: bool) -> None:
    if value:
        _console.print(f"kindle-doctor {__version__}")
        raise typer.Exit()


@app.callback()
def _main(
    version: bool = typer.Option(
        False,
        "--version",
        help="Show the kindle-doctor version and exit.",
        callback=_version_callback,
        is_eager=True,
    ),
) -> None:
    """kindle-doctor — brew doctor, for your Kindle."""


@app.command()
def check(
    json_output: bool = typer.Option(
        False, "--json", help="Emit results as JSON instead of a table."
    ),
    verbose: bool = typer.Option(
        False, "--verbose", help="Show extra detail while running checks."
    ),
) -> None:
    """Run the full diagnostic. Exit 0 if all green, 1 if any check failed."""
    if verbose and not json_output:
        _console.print("[dim]Running kindle-doctor checks…[/dim]")

    results = run_all_checks()

    if json_output:
        _console.print(render_json(results))
    else:
        render_table(results, console=_console)

    raise typer.Exit(code=exit_code(results))


@app.command()
def info(
    json_output: bool = typer.Option(
        False, "--json", help="Emit device info as JSON instead of a table."
    ),
) -> None:
    """Dump detected Kindle device info."""
    volumes = platform_probe.list_mounted_volumes()
    volume = find_kindle_volume(volumes)

    if volume is None:
        if json_output:
            _console.print("null")
        else:
            _console.print(
                "[yellow]No Kindle detected.[/yellow] "
                "Connect your Kindle with a data cable and try again — "
                "run [bold]kindle-doctor check[/bold] to diagnose why."
            )
        raise typer.Exit(code=0)

    device = read_device_info(volume.path)

    if json_output:
        import json as _json

        payload = {
            "volume_path": str(device.volume_path),
            "firmware": device.firmware,
            "model_guess": device.model_guess,
            "book_count": device.book_count,
            "has_clippings": device.has_clippings,
            "has_vocab_db": device.has_vocab_db,
            "total_bytes": device.total_bytes,
            "free_bytes": device.free_bytes,
            "serial": device.serial,
        }
        _console.print(_json.dumps(payload, indent=2))
        raise typer.Exit(code=0)

    table = Table(show_header=False, title="Detected Kindle")
    table.add_column("Field", style="bold")
    table.add_column("Value")

    def _bytes(n: int | None) -> str:
        if n is None:
            return "unknown"
        return f"{n / (1024 * 1024):.0f} MB"

    table.add_row("Volume path", str(device.volume_path))
    table.add_row("Model (guess)", device.model_guess)
    table.add_row("Firmware", device.firmware or "unknown")
    table.add_row("Books on device", str(device.book_count))
    table.add_row("My Clippings.txt", "yes" if device.has_clippings else "no")
    table.add_row("Vocabulary DB", "yes" if device.has_vocab_db else "no")
    table.add_row("Total space", _bytes(device.total_bytes))
    table.add_row("Free space", _bytes(device.free_bytes))
    table.add_row("Serial", device.serial or "not detected")

    _console.print(table)
    raise typer.Exit(code=0)


@app.command()
def watch(
    timeout: int = typer.Option(
        60,
        "--timeout",
        help="Seconds to wait for a Kindle to connect before giving up.",
    ),
) -> None:
    """Poll until a Kindle connects, then run the full diagnostic."""
    poll_interval = 2
    waited = 0

    _console.print(
        f"[dim]Waiting up to {timeout}s for a Kindle to connect…[/dim]"
    )

    while waited <= timeout:
        volumes = platform_probe.list_mounted_volumes()
        if find_kindle_volume(volumes) is not None:
            _console.print("[green]Kindle detected.[/green] Running checks…\n")
            results = run_all_checks()
            render_table(results, console=_console)
            raise typer.Exit(code=exit_code(results))
        time.sleep(poll_interval)
        waited += poll_interval

    _err_console.print(
        f"[red]Timed out[/red] after {timeout}s — no Kindle volume appeared. "
        "Run [bold]kindle-doctor check[/bold] to diagnose the connection."
    )
    raise typer.Exit(code=1)


@app.command("list-checks")
def list_checks_command() -> None:
    """List every diagnostic check with its id and description."""
    table = Table(show_header=True, header_style="bold", title="Diagnostic checks")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Description")

    for check_id, description in list_checks():
        table.add_row(check_id, description)

    _console.print(table)
