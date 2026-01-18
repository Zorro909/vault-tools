"""CLI commands for the embedding daemon."""

from __future__ import annotations

import json
import time

import click
from rich.console import Console
from rich.table import Table

from vault_tools.lib.config import get_settings
from vault_tools.lib.daemon import (
    get_daemon_status,
    get_socket_path,
    is_daemon_running,
    stop_daemon,
)
from vault_tools.lib.daemon_client import ensure_daemon
from vault_tools.lib.exceptions import ConfigError
from vault_tools.lib.logging import get_logger
from vault_tools.lib.version_hash import get_code_version

logger = get_logger(__name__)
console = Console()


@click.group()
def daemon() -> None:
    """Manage the embedding daemon."""
    pass


@daemon.command("start")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.pass_context
def daemon_start(ctx: click.Context, as_json: bool) -> None:
    """Start the embedding daemon."""
    try:
        settings = get_settings()
    except ConfigError as e:
        if as_json:
            click.echo(json.dumps({"error": str(e)}))
        else:
            raise click.ClickException(f"Configuration error: {e}") from e
        return

    socket_path = get_socket_path(settings.daemon.socket_path)

    if is_daemon_running(socket_path):
        if as_json:
            click.echo(json.dumps({"status": "already_running", "socket": str(socket_path)}))
        else:
            console.print(f"[yellow]Daemon already running at {socket_path}[/yellow]")
        return

    client = ensure_daemon(settings)
    if client is None:
        if as_json:
            click.echo(json.dumps({"error": "Failed to start daemon"}))
        else:
            raise click.ClickException("Failed to start daemon")
        return

    client.close()

    if as_json:
        click.echo(
            json.dumps(
                {
                    "status": "started",
                    "socket": str(socket_path),
                    "version": get_code_version()[:12],
                }
            )
        )
    else:
        console.print(f"[green]Daemon started at {socket_path}[/green]")


@daemon.command("stop")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.pass_context
def daemon_stop(ctx: click.Context, as_json: bool) -> None:
    """Stop the embedding daemon."""
    try:
        settings = get_settings()
    except ConfigError as e:
        if as_json:
            click.echo(json.dumps({"error": str(e)}))
        else:
            raise click.ClickException(f"Configuration error: {e}") from e
        return

    socket_path = get_socket_path(settings.daemon.socket_path)

    if not is_daemon_running(socket_path):
        if as_json:
            click.echo(json.dumps({"status": "not_running"}))
        else:
            console.print("[yellow]Daemon is not running[/yellow]")
        return

    stopped = stop_daemon(socket_path)
    if stopped:
        if as_json:
            click.echo(json.dumps({"status": "stopped"}))
        else:
            console.print("[green]Daemon stopped[/green]")
    else:
        if as_json:
            click.echo(json.dumps({"error": "Failed to stop daemon"}))
        else:
            raise click.ClickException("Failed to stop daemon")


@daemon.command("restart")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.pass_context
def daemon_restart(ctx: click.Context, as_json: bool) -> None:
    """Restart the embedding daemon."""
    try:
        settings = get_settings()
    except ConfigError as e:
        if as_json:
            click.echo(json.dumps({"error": str(e)}))
        else:
            raise click.ClickException(f"Configuration error: {e}") from e
        return

    socket_path = get_socket_path(settings.daemon.socket_path)

    # Stop if running
    if is_daemon_running(socket_path):
        stop_daemon(socket_path)
        time.sleep(0.5)

    # Start
    client = ensure_daemon(settings)
    if client is None:
        if as_json:
            click.echo(json.dumps({"error": "Failed to start daemon"}))
        else:
            raise click.ClickException("Failed to start daemon")
        return

    client.close()

    if as_json:
        click.echo(
            json.dumps(
                {
                    "status": "restarted",
                    "socket": str(socket_path),
                    "version": get_code_version()[:12],
                }
            )
        )
    else:
        console.print(f"[green]Daemon restarted at {socket_path}[/green]")


@daemon.command("status")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.pass_context
def daemon_status(ctx: click.Context, as_json: bool) -> None:
    """Show daemon status."""
    try:
        settings = get_settings()
    except ConfigError as e:
        if as_json:
            click.echo(json.dumps({"error": str(e)}))
        else:
            raise click.ClickException(f"Configuration error: {e}") from e
        return

    socket_path = get_socket_path(settings.daemon.socket_path)

    running = is_daemon_running(socket_path)
    status_data = get_daemon_status(socket_path) if running else None
    code_version = get_code_version()

    if as_json:
        result = {
            "running": running,
            "enabled": settings.daemon.enabled,
            "socket": str(socket_path),
            "code_version": code_version[:12],
        }
        if status_data:
            result.update(
                {
                    "daemon_version": status_data.get("version", "")[:12],
                    "pid": status_data.get("pid"),
                    "uptime": status_data.get("uptime"),
                    "request_count": status_data.get("request_count"),
                    "idle_seconds": status_data.get("idle_seconds"),
                    "version_match": status_data.get("version") == code_version,
                }
            )
        click.echo(json.dumps(result))
        return

    # Rich formatted output
    if not running:
        console.print("[red]Daemon is not running[/red]")
        console.print(f"  Socket: {socket_path}")
        console.print(f"  Code version: {code_version[:12]}...")
        console.print(f"  Enabled: {'yes' if settings.daemon.enabled else 'no'}")
        return

    table = Table(title="Daemon Status")
    table.add_column("Property", style="cyan")
    table.add_column("Value")

    table.add_row("Status", "[green]Running[/green]")
    table.add_row("Socket", str(socket_path))

    if status_data:
        daemon_version = status_data.get("version", "")
        version_match = daemon_version == code_version
        version_style = "green" if version_match else "yellow"

        table.add_row("PID", str(status_data.get("pid", "?")))
        table.add_row(
            "Daemon version",
            f"[{version_style}]{daemon_version[:12]}...[/{version_style}]",
        )
        table.add_row("Code version", f"{code_version[:12]}...")
        table.add_row("Version match", "yes" if version_match else "[yellow]no[/yellow]")

        uptime = status_data.get("uptime", 0)
        hours, remainder = divmod(int(uptime), 3600)
        minutes, seconds = divmod(remainder, 60)
        uptime_str = f"{hours}h {minutes}m {seconds}s" if hours else f"{minutes}m {seconds}s"
        table.add_row("Uptime", uptime_str)

        table.add_row("Request count", str(status_data.get("request_count", 0)))

        idle = status_data.get("idle_seconds", 0)
        idle_minutes, idle_seconds = divmod(int(idle), 60)
        idle_str = f"{idle_minutes}m {idle_seconds}s"
        table.add_row("Idle time", idle_str)

        idle_timeout = settings.daemon.idle_timeout
        remaining = max(0, idle_timeout - idle)
        remaining_minutes, remaining_seconds = divmod(int(remaining), 60)
        table.add_row(
            "Time until idle shutdown",
            f"{remaining_minutes}m {remaining_seconds}s",
        )
    else:
        table.add_row("Code version", f"{code_version[:12]}...")
        table.add_row("Details", "[yellow]Unable to fetch[/yellow]")

    console.print(table)
