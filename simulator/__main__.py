"""Start the simulator: python -m simulator [--config config.yaml]

OPC UA server, simulation loop and web UI share one asyncio event loop
(the one NiceGUI/uvicorn runs). Ctrl+C stops everything on Linux and Windows.
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import time

from nicegui import app, ui

from .config import Config, load_config
from .model import MixerModel
from .opcua_server import MixerOpcUaServer
from .ui import build_ui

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


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m simulator", description="m-tec duo-mix 3DCP+ OPC UA simulator")
    parser.add_argument("--config", help="path to the YAML config file (default: config.yaml in the repo root)")
    args = parser.parse_args()

    config = load_config(args.config)
    setup_logging(config)

    model = MixerModel(config, now=time.monotonic())
    server = MixerOpcUaServer(config, model)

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


if __name__ == "__main__":
    main()
