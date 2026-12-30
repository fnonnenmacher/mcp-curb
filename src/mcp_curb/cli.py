"""Command line interface (``mcp-curb`` and ``curb``)."""

import asyncio
import json
from pathlib import Path
from typing import Annotated

import typer

from mcp_curb.env import EnvSubstitutionError
from mcp_curb.server import build_server
from mcp_curb.settings import config_schema, load_config

app = typer.Typer(help="Local guardrails for coding-agent MCP tools.", no_args_is_help=True)

ConfigOption = Annotated[Path, typer.Option("--config", "-c", help="Path to mcp.json.")]
EnvFileOption = Annotated[
    Path | None, typer.Option("--env-file", help="KEY=VALUE file loaded before substitution.")
]


@app.command()
def serve(config: ConfigOption, env_file: EnvFileOption = None) -> None:
    """Run the curb in the foreground (systemd, containers, debugging)."""
    try:
        cfg, _ = load_config(config, env_file)
    except EnvSubstitutionError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(2) from err

    async def run() -> None:
        built = await build_server(cfg)
        listen = cfg.curb.listen
        await built.app.run_async(transport="http", host=listen.host, port=listen.port)

    asyncio.run(run())


@app.command()
def schema() -> None:
    """Print the JSON Schema of the config file."""
    typer.echo(json.dumps(config_schema(), indent=2))
