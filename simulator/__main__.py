"""Start the simulator: python -m simulator [--config config.yaml] [--no-ui]

OPC UA server, simulation loop and web UI share one asyncio event loop
(the one NiceGUI/uvicorn runs). With --no-ui only the OPC UA server and the
simulation loop run (plain asyncio, NiceGUI is not loaded).
Ctrl+C stops everything on Linux and Windows.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import logging.handlers
import time

from .config import Config, load_config
from .model import MixerModel
from .opcua_server import MixerOpcUaServer

log = logging.getLogger("simulator")


def setup_logging(config: Config) -> None:
    config.data_path.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.RotatingFileHandler(
        config.data_path / "simulator.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    logging.basicConfig(
        level=config.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), file_handler],
    )
    # asyncua is chatty on INFO
    logging.getLogger("asyncua").setLevel(logging.WARNING)


async def run_headless(server: MixerOpcUaServer) -> None:
    """Run the OPC UA server and simulation until cancelled (Ctrl+C)."""
    await server.start()
    try:
        await asyncio.Event().wait()  # never set: wait until cancelled
    finally:
        await server.stop()


def run_with_ui(config: Config, model: MixerModel, server: MixerOpcUaServer) -> None:
    # Imported here so --no-ui does not need to load NiceGUI.
    from nicegui import app, ui

    from .ui import build_ui

    app.on_startup(server.start)
    app.on_shutdown(server.stop)
    build_ui(config, model, server)

    log.info("web UI on http://%s:%s", config.web.host, config.web.port)
    ui.run(
        host=config.web.host,
        port=config.web.port,
        title=config.web.title,
        reload=False,  # one process: the OPC UA server must not be started twice
        show=False,  # don't open a browser (headless Pi / service)
        show_welcome_message=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m simulator", description="m-tec duo-mix 3DCP+ OPC UA simulator")
    parser.add_argument("--config", help="path to the YAML config file (default: config.yaml in the repo root)")
    parser.add_argument(
        "--no-ui",
        action="store_true",
        help="run only the OPC UA server and simulation, without the web UI",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    setup_logging(config)

    model = MixerModel(config, now=time.monotonic())
    server = MixerOpcUaServer(config, model)

    if not args.no_ui:
        run_with_ui(config, model, server)
        return

    mode = "auto" if config.simulation.start_in_auto_mode else "manual"
    log.info("running without web UI (%s mode), stop with Ctrl+C", mode)
    try:
        asyncio.run(run_headless(server))
    except KeyboardInterrupt:
        pass  # asyncio.run already cancelled run_headless, so the server is stopped
    log.info("stopped")


if __name__ == "__main__":
    main()
