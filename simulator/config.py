"""Configuration: defaults here, overridden by a YAML file (config.yaml)."""

from __future__ import annotations

import dataclasses
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml


def _base_dir() -> Path:
    """Folder that holds config.yaml and the data folder.

    From source: the repo root (folder that contains the simulator package).
    As a packaged executable (PyInstaller sets sys.frozen): the folder of the
    executable, so config.yaml can be edited next to it.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


REPO_ROOT = _base_dir()
DEFAULT_CONFIG_FILE = REPO_ROOT / "config.yaml"


@dataclass
class OpcUaConfig:
    bind_host: str = "0.0.0.0"  # interface to listen on
    port: int = 4840
    # IP/host put into the endpoint URL the server advertises (GetEndpoints).
    # Must be the address the PLC connects to (real mixer: 10.129.4.73).
    advertised_host: str = "10.129.4.73"
    server_name: str = "m-tec duo-mix 3DCP+ simulator"
    application_uri: str = "urn:m-tec:duo-mix-3dcp-simulator"


@dataclass
class WebConfig:
    host: str = "0.0.0.0"
    port: int = 8080
    title: str = "m-tec duo-mix 3DCP+ simulator"


@dataclass
class SimulationConfig:
    tick_s: float = 0.1  # simulation step / OPC UA update interval
    start_in_auto_mode: bool = True
    livebit_half_period_s: float = 1.0  # Livebit2extern: 1 s high, 1 s low
    heartbeat_timeout_s: float = 5.0  # Livebit2machine supervision (auto mode)
    # Value TimeoutOPC has while the heartbeat timeout is active.
    # NOTE: the old PLC code raised its alarm when TimeoutOPC was FALSE, i.e. it
    # treated TRUE as "OK". Not documented by the supplier - see README.
    timeout_opc_active_value: bool = True


@dataclass
class ScalingConfig:
    mixingpump_raw_max: int = 65535  # set/actual value raw range 0..raw_max
    mixingpump_ramp_s: float = 3.0  # time to ramp 0 -> raw_max
    pressure_bar_at_max_speed: float = 25.0  # actual_value_pressure at full speed
    water_flow_max: float = 4000.0  # l/h, also 100 % control valve
    water_flow_noise: float = 5.0  # +/- l/h noise on actual water flow
    water_temp_c: float = 15.0  # temperatures drift slowly around these
    material_temp_c: float = 20.0
    material_temp_rise_running_c: float = 3.0  # extra material temp while running
    temp_drift_per_s: float = 0.05  # max drift step (°C per second)
    reverse_speed_pct: float = 30.0  # mixing pump speed when running in reverse
    # Pump hopper (wet material) between mixer and mixing pump, in % full
    hopper_fill_pct_per_s: float = 8.0  # while the mixer runs
    hopper_draw_pct_per_s: float = 4.0  # while the pump runs forward at full speed
    wet_probe_level_pct: float = 70.0  # wet material probe loaded at/above this level
    # Local mode (control panel)
    local_water_setpoint: float = 1000.0  # l/h at start, changed with the water +/- buttons
    water_setpoint_step: float = 10.0  # l/h per press of water + or -


@dataclass
class Config:
    opcua: OpcUaConfig = field(default_factory=OpcUaConfig)
    web: WebConfig = field(default_factory=WebConfig)
    simulation: SimulationConfig = field(default_factory=SimulationConfig)
    scaling: ScalingConfig = field(default_factory=ScalingConfig)
    data_dir: str = "data"  # log files; relative paths are relative to the repo root
    log_level: str = "INFO"

    @property
    def data_path(self) -> Path:
        path = Path(self.data_dir)
        return path if path.is_absolute() else REPO_ROOT / path

    @property
    def endpoint_url(self) -> str:
        return f"opc.tcp://{self.opcua.advertised_host}:{self.opcua.port}"


def _update(obj, values: dict, where: str) -> None:
    """Copy values from a dict into a dataclass, recursing into sub-sections."""
    known = {f.name: f for f in dataclasses.fields(obj)}
    for key, value in (values or {}).items():
        if key not in known:
            raise ValueError(f"unknown config key '{where}{key}'")
        current = getattr(obj, key)
        if dataclasses.is_dataclass(current):
            if not isinstance(value, dict):
                raise ValueError(f"config section '{where}{key}' must be a mapping")
            _update(current, value, f"{where}{key}.")
        else:
            # Keep the type of the default (e.g. int port given as "4840")
            setattr(obj, key, type(current)(value) if current is not None else value)


def load_config(path: Path | str | None = None) -> Config:
    """Load the config file. No path: use config.yaml in the repo root if it exists."""
    config = Config()
    file = Path(path) if path else DEFAULT_CONFIG_FILE
    if path and not file.is_file():
        raise FileNotFoundError(f"config file not found: {file}")
    if file.is_file():
        with file.open(encoding="utf-8") as stream:
            _update(config, yaml.safe_load(stream) or {}, "")
    return config
