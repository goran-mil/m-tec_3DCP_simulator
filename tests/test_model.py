"""Model logic with a fake clock (no OPC UA)."""

import pytest

from simulator.config import Config
from simulator.model import DRIVE_TAGS, SCENARIOS, MixerModel


def make_model(auto=True) -> MixerModel:
    cfg = Config()
    cfg.simulation.start_in_auto_mode = auto
    return MixerModel(cfg, now=0.0)


class Clock:
    """Steps the model in 0.1 s ticks and toggles the PLC live bit like the PLC does."""

    def __init__(self, model: MixerModel, plc_heartbeat=True):
        self.model = model
        self.t = 0.0
        self.plc_heartbeat = plc_heartbeat

    def run(self, seconds: float, step=0.1):
        for _ in range(int(round(seconds / step))):
            self.t += step
            if self.plc_heartbeat and int(self.t) % 2 != int(self.t - step) % 2:
                self.model.client_write("Livebit2machine", not self.model.values["Livebit2machine"])
            self.model.tick(self.t)


def start(model: MixerModel, clock: Clock, speed=30000, flow=300.0):
    model.client_count = 1
    model.client_write("set_value_mixingpump", speed)
    model.client_write("set_value_water_flow", flow)
    model.client_write("Remote_start", True)
    clock.run(0.5)


def test_healthy_state_is_ready():
    m = make_model()
    Clock(m).run(0.2)
    assert m.values["Ready_for_operation"]
    assert m.values["emergency_stop_ok"] and not m.values["state_loc_remote"]
    assert not m.values["error"]


@pytest.mark.parametrize("auto", [True, False])
def test_livebit_toggles_every_second_in_both_modes(auto):
    m = make_model(auto)
    clock = Clock(m)
    seen = []
    for _ in range(50):
        clock.run(0.1)
        seen.append(m.values["Livebit2extern"])
    changes = sum(1 for a, b in zip(seen, seen[1:]) if a != b)
    assert 4 <= changes <= 5  # 5 s, toggle every 1 s


def test_livebit_can_be_switched_off():
    m = make_model()
    m.livebit_enabled = False
    value = m.values["Livebit2extern"]
    Clock(m).run(3)
    assert m.values["Livebit2extern"] == value


def test_start_and_stop_by_remote_start():
    m = make_model()
    clock = Clock(m)
    start(m, clock)
    for name in ("aut_mixer", "aut_mixingpump_fc", "state_fc_fwd", "aut_waterpump", "aut_solenoid_valve"):
        assert m.values[name], name
    clock.run(4)  # ramp 0 -> 30000 takes < 3 s
    assert m.values["actual_value_mixingpump"] == 30000
    assert m.values["actual_value_pressure"] > 0
    assert 290 <= m.values["actual_value_water_flow"] <= 310
    assert m.values["state_wetmaterialprobe"]
    assert m.values["runtime_mp_motor"] > 0

    m.client_write("Remote_start", False)
    clock.run(0.2)
    for name in DRIVE_TAGS:
        assert not m.values[name], name
    clock.run(4)
    assert m.values["actual_value_mixingpump"] == 0
    assert m.values["actual_value_water_flow"] == 0


def test_not_started_in_local_mode():
    m = make_model()
    clock = Clock(m)
    m.set_from_ui("state_loc_remote", True)
    start(m, clock)
    assert not m.values["Ready_for_operation"]
    assert m.values["state_remote_start_local"]
    assert not m.values["aut_mixer"]


def test_reverse_run_after_stop():
    m = make_model()
    clock = Clock(m)
    m.set_from_ui("state_reverse_running", 1)
    m.set_from_ui("running_time_reverse", 2)
    start(m, clock)
    m.client_write("Remote_start", False)
    clock.run(0.5)
    assert m.values["state_fc_rwd"] and not m.values["state_fc_fwd"] and not m.values["aut_mixer"]
    clock.run(2)
    assert not m.values["state_fc_rwd"]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.key)
def test_alarm_scenario_and_reset(scenario):
    m = make_model()
    clock = Clock(m)
    start(m, clock)
    assert m.values["aut_mixer"]

    m.trigger(scenario.key)
    clock.run(0.2)
    assert m.values["error"]
    assert m.values["error_no"] == scenario.error_no
    assert not m.values["Ready_for_operation"]
    for name in DRIVE_TAGS:
        assert not m.values[name], name
    if scenario.tag:
        assert m.values[scenario.tag] == scenario.fault_value

    assert not m.reset()  # cause still present
    assert m.values["error"]

    m.clear(scenario.key)
    clock.run(0.2)
    assert m.values["error"]  # latched until reset
    assert m.reset()
    clock.run(0.2)
    assert not m.values["error"] and m.values["error_no"] == 0
    assert m.values["last_errors"] == scenario.error_no
    assert m.values["Ready_for_operation"]


def test_scenario_in_manual_mode_applies_once():
    m = make_model(auto=False)
    m.trigger("emergency_stop")
    assert m.values["error"] and m.values["error_no"] == 9
    assert not m.values["emergency_stop_ok"]


def test_heartbeat_timeout_stops_and_sets_timeout_opc():
    m = make_model()
    clock = Clock(m)
    start(m, clock)
    clock.run(2)
    assert m.values["aut_mixer"] and not m.values["TimeoutOPC"]

    clock.plc_heartbeat = False  # PLC stops toggling Livebit2machine
    clock.run(4)
    assert m.values["aut_mixer"]  # within 5 s
    clock.run(2)
    assert m.values["TimeoutOPC"]  # default: TRUE = timeout
    assert m.values["error"] and m.values["error_no"] == 8
    assert not m.values["aut_mixer"]

    clock.plc_heartbeat = True  # heartbeat back: cause gone, error latched
    clock.run(2)
    assert not m.values["TimeoutOPC"]
    assert m.values["error"]
    m.client_write("Remote_start", False)
    assert m.reset()


def test_no_heartbeat_supervision_without_client():
    m = make_model()
    clock = Clock(m, plc_heartbeat=False)
    clock.run(10)
    assert not m.values["error"]


def test_timeout_opc_polarity_configurable():
    cfg = Config()
    cfg.simulation.timeout_opc_active_value = False
    m = MixerModel(cfg, now=0.0)
    assert m.values["TimeoutOPC"] is True  # healthy = TRUE when active value is FALSE
    m.trigger("heartbeat_timeout")
    assert m.values["TimeoutOPC"] is False


def test_manual_mode_changes_nothing():
    m = make_model(auto=False)
    clock = Clock(m)
    start(m, clock)
    clock.run(2)
    assert not m.values["aut_mixer"]
    assert not m.values["Ready_for_operation"]  # not calculated in manual mode
    assert m.values["actual_value_mixingpump"] == 0


def test_uint_clamped():
    m = make_model()
    m.set_from_ui("set_value_mixingpump", 70000)
    assert m.values["set_value_mixingpump"] == 65535
    m.set_from_ui("set_value_mixingpump", -5)
    assert m.values["set_value_mixingpump"] == 0
