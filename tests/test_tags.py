"""The tag table must match the PLC node table and the real mixer exactly."""

import re
from pathlib import Path

import pytest

from simulator.tags import BOOL, PLC_TAGS, PLC_WRITTEN, REAL, TAGS, TAGS_BY_NAME, UINT

# NODE_NAMES / NODE_SIZES of fbMixerOpcUaClient (PLC), same set and types as browsed
# from the real mixer (oldPlcForReference, "Device 1 (OPC UA Virtual).xti").
B, U, R = BOOL, UINT, REAL
EXPECTED = [
    ("Livebit2DuoMix", B), ("Livebit2machine", B), ("Remote_start", B), ("set_value_mixingpump", U),
    ("set_value_water_flow", R), ("water_control_disable", B), ("state_dosingpump_on", B),
    ("set_value_dosingpump", R),
    ("reserve_DO_1", B), ("reserve_DO_2", B), ("reserve_DO_3", B), ("reserve_DO_4", B), ("reserve_DO_5", B),
    ("reserve_DO_6", B), ("reserve_DO_7", B), ("reserve_DO_8", B), ("reserve_AO_1", U), ("reserve_AO_2", U),
    ("Livebit2extern", B), ("error", B), ("error_no", U), ("last_errors", U), ("TimeoutOPC", B),
    ("emergency_stop_ok", B), ("state_circuit_breaker_fc_ok", B), ("state_circuit_breaker_ok", B),
    ("state_fc_error", B), ("state_safety_mixer", B), ("state_safety_mp", B), ("state_water_pressure_ok", B),
    ("Ready_for_operation", B), ("Remote_connected", B), ("aut_mixer", B), ("state_fc_fwd", B),
    ("state_fc_rwd", B), ("aut_mixingpump_fc", B), ("aut_mixingpump_net", B), ("aut_solenoid_valve", B),
    ("aut_waterpump", B), ("dry_run_protection", U), ("water_start_control", U), ("state_reverse_running", U),
    ("running_time_reverse", U), ("state_loc_remote", B), ("state_machine_on", B), ("state_mp_fc_net", B),
    ("state_relay_lock_on", B), ("state_relay_rotary_switch", B), ("state_remote_start_local", B),
    ("actual_value_mixingpump", U), ("actual_value_mat_temp", R), ("actual_value_pressure", R),
    ("actual_value_water_flow", R), ("actual_value_water_temp", R), ("actual_value_water_valve", R),
    ("delay_dry_material_probe", U), ("delay_time_wet_material_probe_dynamically", U),
    ("delay_time_wet_material_probe_statically", U), ("state_delay_time_wet_material_probe", U),
    ("state_drymaterialprobe", B), ("state_wetmaterialprobe", B),
    ("state_light_fc_fwd", B), ("state_light_fc_rwd", B), ("state_light_mixer", B),
    ("state_light_solenoidvalve", B), ("state_light_waterpump", B), ("state_light_waterset_on", B),
    ("state_light_wetmaterialprobe", B),
    ("dial_value_mixingpump", R), ("button_mixer", B), ("button_mixing_pump_fwd", B),
    ("button_mixing_pump_rwd", B), ("button_solenoid_valve", B), ("button_value_water_down", B),
    ("button_value_water_up", B), ("button_waterpump", B),
    ("reserve_AI_1", R), ("reserve_AI_2", R), ("reserve_AI_3", R), ("reserve_AI_4", U), ("reserve_AI_5", U),
    ("reserve_DI_1", B), ("reserve_DI_2", B), ("reserve_DI_3", B), ("reserve_DI_4", B), ("reserve_DI_5", B),
    ("reserve_DI_6", B), ("reserve_DI_7", B), ("reserve_DI_8", B), ("reserve_DI_9", B), ("reserve_DI_10", B),
    ("runtime_mixer_motor", R), ("runtime_mp_motor", R), ("runtime_ms_motor", R), ("runtime_ts_motor", R),
    ("runtime_wormpump", R), ("runtime_wp_motor", R),
]

PLC_FB = Path(__file__).resolve().parents[2] / "tc3-ConcretePrintingCell-Plc" / "ConcretePrintingCell" / "POUs" / "FBs" / "fbMixerOpcUaClient.TcPOU"
SIZE_TO_TYPE = {1: BOOL, 2: UINT, 4: REAL}


def test_97_plc_nodes_in_plc_order_with_types():
    assert len(EXPECTED) == 97
    assert [(t.name, t.dtype) for t in PLC_TAGS] == EXPECTED


def test_names_unique():
    assert len(TAGS_BY_NAME) == len(TAGS)


def test_plc_written_nodes_are_writable():
    for name in PLC_WRITTEN:
        assert TAGS_BY_NAME[name].writable, name


def test_status_nodes_read_only():
    for name in ("error", "error_no", "Ready_for_operation", "actual_value_mixingpump", "Livebit2extern"):
        assert not TAGS_BY_NAME[name].writable, name


def test_runtime_comp_motor_not_exposed():
    # Red in OpcUaIntegrationTesting.xlsx: documented but missing on the real mixer
    assert "runtime_comp_motor" not in TAGS_BY_NAME


@pytest.mark.skipif(not PLC_FB.is_file(), reason="PLC repo not next to this repo")
def test_matches_plc_source():
    """Cross-check with NODE_NAMES / NODE_SIZES in the PLC. Fails if the PLC node table changed."""
    text = PLC_FB.read_text(encoding="utf-8-sig")
    names_block = re.search(r"NODE_NAMES\s*:.*?:=\s*\[(.*?)\];", text, re.S).group(1)
    sizes_block = re.search(r"NODE_SIZES\s*:.*?:=\s*\[(.*?)\];", text, re.S).group(1)
    names = re.findall(r"'([^']+)'", names_block)
    sizes = [int(n) for n in re.findall(r"\b(\d+)\b", re.sub(r"//[^\n]*", "", sizes_block))]
    plc = [(n, SIZE_TO_TYPE[s]) for n, s in zip(names, sizes)]
    assert len(names) == len(sizes)
    assert plc == [(t.name, t.dtype) for t in PLC_TAGS]
    write_indexes = re.search(r"WRITE_NODE_INDEXES\s*:.*?:=\s*\[(.*?)\];", text, re.S).group(1)
    written = [names[int(i) - 1] for i in re.findall(r"\d+", write_indexes)]
    assert tuple(written) == PLC_WRITTEN
