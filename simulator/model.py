"""Mixer model: tag values, auto-mode state logic and alarm scenarios.

Plain Python, no OPC UA and no UI code, so it can be tested on its own.
The OPC UA server pushes client writes in (client_write) and copies changed
values out (pop_changed). The web UI calls set_from_ui, trigger, clear, reset.

Time is passed in explicitly (tick(now)) so tests can run with a fake clock.
Physics is NOT the point: the logic is kept simple and readable.
"""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass

from .config import Config
from .tags import PLC_WRITTEN, TAGS, TAGS_BY_NAME, coerce

log = logging.getLogger(__name__)


# --- Error numbers -------------------------------------------------------------
# Source: duo-mix 3DCP+ operating instructions part 2, chapter "Troubleshooting",
# table "Malfunctions, error notifications" (display error codes). Assumption: the
# OPC UA node error_no carries the same number as the display. Not confirmed.
ERROR_WATER_PRESSURE = 1  # "1": mixer cannot be switched on, water pressure too low
ERROR_CIRCUIT_BREAKER = 2  # "2": motor circuit breaker (Q1..Q4) triggered
ERROR_SAFETY_MIXING_PUMP = 3  # manual says "1..3": safety switch mixing pump open (ambiguous)
ERROR_SAFETY_MIXER = 3  # manual says "2..3": safety switch mixer open (ambiguous)
ERROR_DRY_MATERIAL = 4  # "4": dry material missing
ERROR_FC = 5  # "5": frequency inverter in error mode
ERROR_HEARTBEAT = 8  # "8": OPC UA interface malfunction, missing toggle bit
ERROR_EMERGENCY_STOP = 9  # "9": external emergency stop


@dataclass(frozen=True)
class Scenario:
    """An alarm scenario: a status tag that goes to its fault value."""

    key: str
    label: str
    tag: str | None  # status tag that shows the cause (None: heartbeat)
    fault_value: bool  # value of `tag` while the fault is present
    error_no: int


HEARTBEAT = "heartbeat_timeout"

SCENARIOS: list[Scenario] = [
    Scenario("emergency_stop", "Emergency stop (external)", "emergency_stop_ok", False, ERROR_EMERGENCY_STOP),
    Scenario("fc_error", "Frequency converter error", "state_fc_error", True, ERROR_FC),
    Scenario("circuit_breaker", "Motor circuit breaker tripped", "state_circuit_breaker_ok", False, ERROR_CIRCUIT_BREAKER),
    Scenario("safety_mixer", "Safety circuit mixer open", "state_safety_mixer", False, ERROR_SAFETY_MIXER),
    Scenario("safety_mixing_pump", "Safety circuit mixing pump open", "state_safety_mp", False, ERROR_SAFETY_MIXING_PUMP),
    Scenario("water_pressure", "Water pressure low", "state_water_pressure_ok", False, ERROR_WATER_PRESSURE),
    Scenario("dry_material", "Dry material empty", "state_drymaterialprobe", True, ERROR_DRY_MATERIAL),
    Scenario(HEARTBEAT, "Heartbeat timeout (Livebit2machine)", None, True, ERROR_HEARTBEAT),
]
SCENARIOS_BY_KEY = {s.key: s for s in SCENARIOS}

# Outputs of the running drives (all FALSE when stopped)
DRIVE_TAGS = (
    "aut_mixer",
    "aut_mixingpump_fc",
    "aut_mixingpump_net",
    "aut_waterpump",
    "aut_solenoid_valve",
    "state_fc_fwd",
    "state_fc_rwd",
    "state_light_fc_fwd",
    "state_light_fc_rwd",
    "state_light_mixer",
    "state_light_waterpump",
    "state_light_solenoidvalve",
)

# Client writes that are worth a log line (Livebit2machine changes every second)
_LOGGED_WRITES = tuple(n for n in PLC_WRITTEN if n != "Livebit2machine")


class MixerModel:
    def __init__(self, config: Config, now: float = 0.0) -> None:
        self.cfg = config.simulation
        self.scale = config.scaling
        self.values: dict[str, bool | int | float] = {t.name: t.start_value for t in TAGS}
        self._changed: set[str] = set(self.values)  # names to copy to the server

        self.auto_mode = self.cfg.start_in_auto_mode
        self.livebit_enabled = True  # Livebit2extern toggling on/off (UI)
        self.client_count = 0  # set by the OPC UA server

        # Heartbeat supervision of Livebit2machine
        self._last_livebit_value = self.values["Livebit2machine"]
        self._last_livebit_change = now
        self._watch_armed = False
        self.heartbeat_timed_out = False  # watchdog result (auto mode)
        self.heartbeat_forced = False  # heartbeat scenario triggered from the UI

        self._last_toggle = now
        self._last_tick = now
        self.running = False  # pump/mixer running forward (auto mode)
        self._reverse_until: float | None = None  # end of reverse run after stop
        self._pump_raw = 0.0  # actual pump speed, float for a smooth ramp

        self.set_healthy_state()
        self._update_timeout_opc()

    # --- value access --------------------------------------------------------
    def _set(self, name: str, value) -> None:
        value = coerce(TAGS_BY_NAME[name].dtype, value)
        if self.values[name] != value:
            self.values[name] = value
            self._changed.add(name)

    def get(self, name: str):
        return self.values[name]

    def pop_changed(self) -> dict[str, bool | int | float]:
        """Values changed since the last call (for the OPC UA server)."""
        changed = {name: self.values[name] for name in self._changed}
        self._changed.clear()
        return changed

    def client_write(self, name: str, value) -> None:
        """An OPC UA client wrote a node."""
        old = self.values.get(name)
        self._set(name, value)
        if name in _LOGGED_WRITES and old != self.values[name]:
            log.info("client wrote %s = %s", name, self.values[name])

    def set_from_ui(self, name: str, value) -> None:
        """The web UI changed a tag (any tag, in any mode)."""
        self._set(name, value)
        log.info("UI set %s = %s", name, self.values[name])

    # --- states --------------------------------------------------------------
    def set_healthy_state(self) -> None:
        """Default healthy state: e-stop ok, safety closed, machine on, remote selected."""
        for name in (
            "emergency_stop_ok",
            "state_circuit_breaker_fc_ok",
            "state_circuit_breaker_ok",
            "state_safety_mixer",
            "state_safety_mp",
            "state_water_pressure_ok",
            "state_machine_on",
            "state_relay_lock_on",
            "state_relay_rotary_switch",
            "state_mp_fc_net",
            "Remote_connected",
        ):
            self._set(name, True)
        self._set("state_fc_error", False)
        self._set("state_drymaterialprobe", False)
        self._set("state_loc_remote", False)  # FALSE = remote
        self.heartbeat_forced = False

    def set_auto_mode(self, enabled: bool) -> None:
        self.auto_mode = enabled
        log.info("auto mode %s", "on" if enabled else "off")

    # --- alarm scenarios -----------------------------------------------------
    def is_active(self, key: str) -> bool:
        """True while the cause of a scenario is present."""
        s = SCENARIOS_BY_KEY[key]
        if s.tag is None:
            return self.heartbeat_forced or self.heartbeat_timed_out
        return self.values[s.tag] == s.fault_value

    def active_scenarios(self) -> list[Scenario]:
        return [s for s in SCENARIOS if self.is_active(s.key)]

    def trigger(self, key: str) -> None:
        """Set the cause of a scenario and apply the fault (both modes)."""
        s = SCENARIOS_BY_KEY[key]
        if s.tag is None:
            self.heartbeat_forced = True
        else:
            self._set(s.tag, s.fault_value)
        log.warning("scenario triggered: %s", s.label)
        self._apply_faults()

    def clear(self, key: str) -> None:
        """Remove the cause of a scenario. The error stays until reset()."""
        s = SCENARIOS_BY_KEY[key]
        if s.tag is None:
            self.heartbeat_forced = False
            self.heartbeat_timed_out = False
        else:
            self._set(s.tag, not s.fault_value)
        log.info("scenario cause cleared: %s", s.label)

    def reset(self) -> bool:
        """Reset the error if no cause is present. Returns True if reset."""
        if self.active_scenarios():
            log.info("reset refused, cause still present")
            return False
        if self.values["error"]:
            self._set("last_errors", self.values["error_no"])
        self._set("error", False)
        self._set("error_no", 0)
        self._update_timeout_opc()
        log.info("error reset")
        return True

    def _apply_faults(self) -> None:
        """Latch error/error_no for the first active cause and stop the drives."""
        active = self.active_scenarios()
        self._update_timeout_opc()
        if not active:
            return
        if not self.values["error"]:
            log.warning("error %s: %s", active[0].error_no, active[0].label)
        self._set("error", True)
        if self.values["error_no"] == 0:
            self._set("error_no", active[0].error_no)
        self._set("Ready_for_operation", False)
        self._stop_drives()

    def _update_timeout_opc(self) -> None:
        active = self.heartbeat_forced or self.heartbeat_timed_out
        value = self.cfg.timeout_opc_active_value if active else not self.cfg.timeout_opc_active_value
        self._set("TimeoutOPC", value)

    def _stop_drives(self) -> None:
        self.running = False
        self._reverse_until = None
        for name in DRIVE_TAGS:
            self._set(name, False)

    # --- cyclic -------------------------------------------------------------
    def tick(self, now: float) -> None:
        dt = max(0.0, now - self._last_tick)
        self._last_tick = now

        # Live bit to the PLC, in both modes
        if self.livebit_enabled and now - self._last_toggle >= self.cfg.livebit_half_period_s:
            self._set("Livebit2extern", not self.values["Livebit2extern"])
            self._last_toggle = now

        # Track changes of the PLC live bit (also in manual mode, for the UI)
        if self.values["Livebit2machine"] != self._last_livebit_value:
            self._last_livebit_value = self.values["Livebit2machine"]
            self._last_livebit_change = now

        if not self.auto_mode:
            return

        self._watch_heartbeat(now)
        self._apply_faults()
        self._update_status()
        self._run_drives(now, dt)
        self._update_actual_values(dt)

    def heartbeat_alive(self, now: float) -> bool:
        """Livebit2machine changed within the heartbeat timeout."""
        return now - self._last_livebit_change < self.cfg.heartbeat_timeout_s

    def _watch_heartbeat(self, now: float) -> None:
        # Supervise while a client is connected, or while the drives run
        # (a PLC that disconnects while running must also stop the mixer).
        armed = self.client_count > 0 or self.running
        if armed and not self._watch_armed:
            self._last_livebit_change = now  # grace time after (re)connect
        self._watch_armed = armed
        timed_out = armed and not self.heartbeat_alive(now)
        if timed_out != self.heartbeat_timed_out:
            log.warning("heartbeat %s", "timeout" if timed_out else "back")
        self.heartbeat_timed_out = timed_out

    def _update_status(self) -> None:
        v = self.values
        safety_ok = (
            v["emergency_stop_ok"]
            and v["state_safety_mixer"]
            and v["state_safety_mp"]
            and v["state_circuit_breaker_ok"]
            and v["state_circuit_breaker_fc_ok"]
            and not v["state_fc_error"]
        )
        local = v["state_loc_remote"]
        no_error = not v["error"]
        self._set("Ready_for_operation", v["state_machine_on"] and not local and no_error and safety_ok)
        self._set("state_remote_start_local", v["state_machine_on"] and local and no_error and safety_ok)

    def _run_drives(self, now: float, dt: float) -> None:
        v = self.values
        remote_start = bool(v["Remote_start"])
        ready = v["Ready_for_operation"]

        if self.running and not ready:
            self._stop_drives()  # fault or not ready: stop at once, no reverse run
        elif not self.running and remote_start and ready:
            self.running = True
            self._reverse_until = None
            log.info("started by Remote_start")
        elif self.running and not remote_start:
            self.running = False
            log.info("stopped by Remote_start")
            if v["state_reverse_running"] == 1 and v["running_time_reverse"] > 0:
                self._reverse_until = now + v["running_time_reverse"]

        reversing = self._reverse_until is not None and now < self._reverse_until and ready
        if not reversing:
            self._reverse_until = None

        on_fc = v["state_mp_fc_net"]
        pump = self.running or reversing
        self._set("aut_mixingpump_fc", pump and on_fc)
        self._set("aut_mixingpump_net", pump and not on_fc)
        self._set("state_fc_fwd", self.running and on_fc)
        self._set("state_fc_rwd", reversing and on_fc)
        self._set("state_light_fc_fwd", self.running)
        self._set("state_light_fc_rwd", reversing)
        self._set("aut_mixer", self.running)
        self._set("state_light_mixer", self.running)
        water = self.running and not v["water_control_disable"]
        self._set("aut_waterpump", water)
        self._set("state_light_waterpump", water)
        self._set("aut_solenoid_valve", water)
        self._set("state_light_solenoidvalve", water)
        self._set("state_wetmaterialprobe", self.running)
        self._set("state_light_wetmaterialprobe", self.running)

    def _update_actual_values(self, dt: float) -> None:
        v = self.values
        s = self.scale

        # Pump speed ramps toward the set value (forward) or to 0 (stopped)
        on_fc = v["state_mp_fc_net"]
        if self.running and on_fc:
            target = min(float(v["set_value_mixingpump"]), float(s.mixingpump_raw_max))
        elif v["state_fc_rwd"]:
            target = float(s.mixingpump_raw_max) * 0.3  # fixed reverse speed
        else:
            target = 0.0
        step = s.mixingpump_raw_max / s.mixingpump_ramp_s * dt if s.mixingpump_ramp_s > 0 else float("inf")
        if self._pump_raw < target:
            self._pump_raw = min(target, self._pump_raw + step)
        else:
            self._pump_raw = max(target, self._pump_raw - step)
        self._set("actual_value_mixingpump", self._pump_raw)

        speed = self._pump_raw / s.mixingpump_raw_max if s.mixingpump_raw_max else 0.0
        self._set("actual_value_pressure", round(s.pressure_bar_at_max_speed * speed, 2))

        # Water flow follows the set value with a little noise
        if v["aut_waterpump"]:
            flow = float(v["set_value_water_flow"]) + random.uniform(-s.water_flow_noise, s.water_flow_noise)
            flow = max(0.0, min(s.water_flow_max, flow))
        else:
            flow = 0.0
        self._set("actual_value_water_flow", round(flow, 1))
        self._set("actual_value_water_valve", round(100.0 * flow / s.water_flow_max, 1) if s.water_flow_max else 0.0)

        # Temperatures drift slowly around their set points
        mat_target = s.material_temp_c + (s.material_temp_rise_running_c if self.running else 0.0)
        self._set("actual_value_water_temp", self._drift(v["actual_value_water_temp"], s.water_temp_c, dt))
        self._set("actual_value_mat_temp", self._drift(v["actual_value_mat_temp"], mat_target, dt))

        # Runtime counters in hours
        hours = dt / 3600.0
        pump = v["aut_mixingpump_fc"] or v["aut_mixingpump_net"]
        for name, on in (
            ("runtime_mp_motor", pump),
            ("runtime_wormpump", pump),
            ("runtime_mixer_motor", v["aut_mixer"]),
            ("runtime_ms_motor", v["aut_mixer"]),
            ("runtime_ts_motor", v["aut_mixer"]),
            ("runtime_wp_motor", v["aut_waterpump"]),
        ):
            if on:
                self._set(name, v[name] + hours)

    def _drift(self, value: float, target: float, dt: float) -> float:
        """Move a temperature a small random step toward its target."""
        max_step = self.scale.temp_drift_per_s * dt
        toward = max(-max_step, min(max_step, target - value))
        return value + toward + random.uniform(-max_step, max_step) * 0.5
