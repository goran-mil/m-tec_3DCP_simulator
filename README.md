# m-tec_3DCP_simulator

Simulator of the OPC UA server in the **m-tec duo-mix 3DCP+** concrete
mixer/pump (CODESYS controller "B-Fortis CC-Slim S04"), with a web UI.

It is used to test the OPC UA communication of the concrete printing cell PLC
(`tc3-ConcretePrintingCell-Plc`, FB `fbMixerOpcUaClient`) without the real
mixer. The PLC connects to the simulator exactly as to the real mixer: same
endpoint, namespace URI, node IDs and data types. No PLC change is needed.

> ⚠️ **Only ONE of simulator and real mixer may be on the PLC network at a
> time.** Both use the IP address **10.129.4.73**.

Runs on **Linux** (Raspberry Pi OS Bookworm or another small PC) and
**Windows 11**, Python 3.11 or newer.

## Quick start

Linux:

```bash
git clone <repo-url> m-tec_3DCP_simulator
cd m-tec_3DCP_simulator
deploy/run.sh                       # creates .venv, installs, starts
```

Windows 11 (Python from python.org, "py launcher" ticked):

```bat
cd m-tec_3DCP_simulator
deploy\run.bat
```

Both start the same thing: `python -m simulator [--config config.yaml] [--no-ui]`.
Open the web UI at `http://<simulator-ip>:8080`. Stop with **Ctrl+C**.

`--no-ui` runs only the OPC UA server and the simulation, without the web UI
(port 8080 stays closed, NiceGUI is not loaded). The simulator starts in the
mode set by `simulation.start_in_auto_mode` and in the healthy state; without the
UI, alarms and manual values can't be set. The options also pass through the
start helpers, e.g. `deploy/run.sh --no-ui` or `deploy\run.bat --no-ui`.

Manual install, if you prefer:

```bash
python3 -m venv .venv            # Windows: py -3 -m venv .venv
.venv/bin/pip install -r requirements.txt    # Windows: .venv\Scripts\pip ...
.venv/bin/python -m simulator
```

Network setup (static IP 10.129.4.73), Windows firewall rules and autostart
(systemd / Task Scheduler): see [deploy/NETWORK.md](deploy/NETWORK.md).

### Standalone executable (no Python on the target PC)

For a PC without Python, build one executable that contains Python and all
packages. Build it on a PC that has the repo and Python (build on Windows for
Windows, on Linux for Linux):

```bat
.venv\Scripts\pip install -r requirements-build.txt
.venv\Scripts\python deploy\build_exe.py
```

The result is the folder `dist\m-tec-simulator\` with `m-tec-simulator.exe`
and `config.yaml`. Copy the whole folder to the target PC and start
`m-tec-simulator.exe` (double-click, or from a console to add `--no-ui` /
`--config`). `config.yaml` and the `data` log folder are used next to the
executable. Notes:

- The first start takes a few seconds (the exe unpacks itself to a temp folder).
- Windows SmartScreen may warn about an unknown publisher (the exe is not
  signed): *More info → Run anyway*. Some antivirus tools are suspicious of
  PyInstaller executables; allow it if needed.
- Windows Defender Firewall asks for access on the first start: allow it, or
  create the port rules in [deploy/NETWORK.md](deploy/NETWORK.md).
- Rebuild the exe after every change to the simulator; `dist/` and `build/`
  are not in Git.

## OPC UA interface

| Item | Value |
|------|-------|
| Endpoint | `opc.tcp://10.129.4.73:4840` (listens on `0.0.0.0:4840`) |
| Security | Policy None, anonymous login |
| Namespace URI | `CODESYSSPV3/3S/IecVarAccess` (index resolved at runtime) |
| Node IDs | `ns=<idx>;s=\|var\|B-Fortis CC-Slim S04.Application.GVL_OPC.<name>` |
| Nodes | the 97 nodes of the PLC node table + 1 extra (see below) |
| Data types | BOOL → Boolean, UINT → UInt16, REAL → Float |

The tag table is in [simulator/tags.py](simulator/tags.py) (single source of
truth; the address space, the UI and the tests are generated from it). Sources:

1. The PLC client `fbMixerOpcUaClient` (`NODE_NAMES`, `NODE_SIZES`,
   `WRITE_NODE_INDEXES`) and `typeMixerOpcUaIn`.
2. The old, machine-tested PLC project (`oldPlcForReference`): the node IDs and
   types browsed from the real mixer (TwinCAT "OPC UA Virtual" device).
3. The supplier list `OpcUaIntegrationTesting.xlsx` (direction, range, text).

Access for OPC UA clients:

- **Writable:** every "signal to duo-mix" node: `Livebit2machine`,
  `Livebit2DuoMix`, `Remote_start`, `set_value_mixingpump`,
  `set_value_water_flow`, `water_control_disable`, dosing pump, reserve DO/AO,
  and the runtime counters (reset via OPC UA).
- **Read-only:** everything else (writes return `BadNotWritable`).
- The PLC writes 4 nodes every cycle: `Livebit2machine`, `Remote_start`,
  `set_value_mixingpump`, `set_value_water_flow` (marked "PLC writes" in the UI).
- The web UI can change every tag.

## Web UI

- **Control panel** (top): looks like the machine's control panel, see
  [Control panel](#control-panel-local-operation) below.
- Header: warning about the shared IP, endpoint URL, number of connected
  clients, PLC heartbeat (`Livebit2machine` alive / missing), `Livebit2extern`,
  error state.
- **Auto mode** switch (off = manual mode), **Livebit2extern toggling** switch
  (switch off to test the PLC's heartbeat supervision), **Reset error**,
  **Restore healthy state**.
- **Alarm scenarios:** one switch per scenario (on = cause present). The error
  stays latched until *Reset error*; reset is refused while a cause is present.
- **All tags**, grouped like the PLC node table: live value, set control
  (Toggle for bools, input + Enter for numbers), unit, range, access, description.
  Hover a tag name to see the full node ID.

## Behaviour

**Both modes:** `Livebit2extern` toggles every 1 s (unless switched off).
Client writes are always stored.

**Manual mode:** nothing else changes unless you set it in the UI. An alarm
scenario switch applies its effect once (status bit, `error`, `error_no`,
drives off).

**Auto mode** (simple state logic, no physics):

- Start state is "healthy": e-stop ok, safety circuits closed, circuit breakers
  ok, water pressure ok, machine on, relay lock on, remote selected
  (`state_loc_remote` = FALSE), FC selected, remote control connected.
- `Ready_for_operation` = machine on AND remote selected AND remote control
  connected AND no error AND safety ok. `state_remote_start_local` = machine on
  AND local selected AND no error AND safety ok.
- `Remote_start` TRUE while ready: the mixing pump runs forward (FC, or mains
  if selected) and the mixer runs in automatic (see *pump hopper* below).
  `Remote_start` FALSE stops them; if `state_reverse_running` = 1 the pump runs
  in reverse for `running_time_reverse` seconds. `Remote_start` is
  level-triggered: if it is still TRUE after a reset, the machine starts again.
- **Pump hopper and wet material probe:** the mixer fills the pump hopper, the
  pump empties it (faster at higher speed). When the level reaches the probe
  (`wet_probe_level_pct`, 70 %) the probe is loaded and the mixer, water pump and
  solenoid valve stop; the pump keeps running. When the probe is free again, the
  mixer restarts after the delay (`delay_time_wet_material_probe_statically`,
  or the dynamic delay if `state_delay_time_wet_material_probe` = 1: the set time
  at standstill, 0 s at full speed). `state_light_mixer` shows the mixer
  function is on; `aut_mixer` shows the mixer motor actually runs.
- While running: `actual_value_mixingpump` ramps to its target (remote:
  `set_value_mixingpump`; local: potentiometer; mains: full speed; reverse:
  `reverse_speed_pct`); water flows while the solenoid valve is open (remote:
  `set_value_water_flow`, local: panel water set value, small noise; no water
  with the mixer if `water_control_disable`); pressure is proportional to
  forward speed (low when the hopper is empty, 0 in reverse); control valve %
  follows flow; temperatures drift slowly; runtime counters (hours) count up.
- **Heartbeat watch** (remote mode only): while a client is connected (or the
  PLC runs the machine), if `Livebit2machine` does not change for
  `heartbeat_timeout_s` (5 s), the simulator sets `TimeoutOPC`, error 8 and
  stops the drives. Note: starting via `Remote_start` from the UI without a PLC
  therefore stops after 5 s; use the control panel in local mode instead.
- An emergency stop also switches the machine off (self-retaining relay
  drops): after reset, press **On** on the panel (or *Restore healthy state*).

### Control panel (local operation)

The panel at the top of the web UI simulates the machine's own control panel.
Its elements come from the wiring diagram and the operating instructions; the
**layout and the exact behaviour are a best guess**, not an m-tec spec. The
panel only works in auto mode (greyed out in manual mode).

| Element | Simulated behaviour | Tags |
|---------|--------------------|------|
| Display (4 digits) | error number; `6` = ready, waiting for release from remote; water set value for 3 s after −/+; water flow while water runs; `0` otherwise; blank when off | – |
| On / Off (dual push button) + lamp *Control ON* | On switches the machine on and acknowledges a latched error; refused while an error cause is present. Off stops everything. | `state_machine_on`, `state_relay_lock_on` |
| Emergency stop | Same as the e-stop alarm scenario; click again to release | `emergency_stop_ok` |
| Selector local / remote | Changing it stops all drives | `state_loc_remote` |
| Selector FC / mains | Mixing pump on frequency converter (speed from set value / potentiometer) or mains (full speed); changing it stops all drives | `state_mp_fc_net` |
| Mixing pump forward / reverse | Toggles the pump on/off in that direction (local mode) | `button_mixing_pump_fwd/rwd`, `state_light_fc_fwd/rwd` |
| Potentiometer | Pump speed in local mode, 0–100 % = 0–10000 | `dial_value_mixingpump` |
| Mixer | Toggles mixer automatic (mixer + water on wet probe demand) | `button_mixer`, `state_light_mixer` |
| Water pump | Toggles the water pump alone (e.g. cleaning) | `button_waterpump`, `state_light_waterpump` |
| Water flow (solenoid valve) | Toggles the solenoid valve alone | `button_solenoid_valve`, `state_light_solenoidvalve` |
| Water set value −/+ | Changes the local water set value by `water_setpoint_step`; lamp + display show it for 3 s | `button_value_water_down/up`, `state_light_waterset_on` |
| Wet material probe lamp | Probe loaded | `state_light_wetmaterialprobe` |

Each clicked button reads TRUE in its `button_*` tag for 0.3 s (also in
remote mode, where the button has no other effect). The *Machine* box shows the
hopper level, pump speed, hose pressure and water flow.

Not simulated (no OPC UA tags or unclear): main switch, switch "Cleaning",
switch probe "ON/OFF", the two-hand start (on + mixer within 0.5 s) used while
setting the consistency, a pump-held-by-button (jog) mode.

Alarm scenarios and error numbers (`error_no`):

| Scenario | Status tag → fault value | `error_no` |
|----------|--------------------------|-----------|
| Emergency stop (external) | `emergency_stop_ok` → FALSE | 9 |
| Frequency converter error | `state_fc_error` → TRUE | 5 |
| Motor circuit breaker tripped | `state_circuit_breaker_ok` → FALSE | 2 |
| Safety circuit mixer open | `state_safety_mixer` → FALSE | 3 * |
| Safety circuit mixing pump open | `state_safety_mp` → FALSE | 3 * |
| Water pressure low | `state_water_pressure_ok` → FALSE | 1 |
| Dry material empty | `state_drymaterialprobe` → TRUE | 4 |
| Heartbeat timeout | `TimeoutOPC` active | 8 |

The numbers are the display error codes from the operating instructions
(part 2, "Troubleshooting → Malfunctions, error notifications"). Assumption:
`error_no` carries the same number. \* The manual gives "1..3" (mixing pump)
and "2..3" (mixer) for the safety switches; 3 is used for both. All numbers are
defined in one place: the `ERROR_*` constants in
[simulator/model.py](simulator/model.py). After a reset, `last_errors` holds the
previous `error_no` (simulator assumption; the node is undocumented).

## Known differences / open points

- **`water_control_disable`** (PLC, and browsed from the real machine by the
  old PLC) vs **`mixer_water_control_disable`** (machine list in
  `OpcUaIntegrationTesting.xlsx`). The simulator exposes both; only
  `water_control_disable` affects the simulation. The extra node is marked
  "extra" in the UI and is not mirrored.
- **`runtime_comp_motor`** is in the supplier document but missing on the real
  machine (red in the integration test sheet). Not exposed.
- **`TimeoutOPC` polarity is unknown.** The old PLC code raised its alarm when
  `TimeoutOPC` was FALSE (i.e. treated TRUE as OK). The simulator default is
  TRUE = timeout active. Change it with `simulation.timeout_opc_active_value`.
- **`Livebit2DuoMix`** is deprecated but still read by the PLC: exposed, not used.
- Supplier ranges say 0-65536 for UInt16 values: clamped to 0-65535.
- **Access level:** on the real server every node reported read+write (AccessLevel 3).
  The simulator makes only the "signal to duo-mix" nodes writable.
- Address space: the real CODESYS server has a deeper folder tree
  (DeviceSet/…/GlobalVars). The simulator puts the `GVL_OPC` object (same node
  ID) directly under Objects. The PLC uses node IDs only, so this does not matter for it.

## Configuration

[config.yaml](config.yaml) in the repo root is used by default; another file
can be given with `--config`. Every key is optional (defaults in
[simulator/config.py](simulator/config.py)):

| Key | Default | Meaning |
|-----|---------|---------|
| `opcua.bind_host` / `opcua.port` | `0.0.0.0` / `4840` | where the OPC UA server listens |
| `opcua.advertised_host` | `10.129.4.73` | IP in the advertised endpoint URL (must be the IP the PLC uses) |
| `web.host` / `web.port` | `0.0.0.0` / `8080` | web UI |
| `simulation.tick_s` | `0.1` | simulation step |
| `simulation.start_in_auto_mode` | `true` | mode after start |
| `simulation.heartbeat_timeout_s` | `5.0` | Livebit2machine supervision |
| `simulation.timeout_opc_active_value` | `true` | value of TimeoutOPC during a timeout |
| `scaling.*` | | pump raw range and ramp, reverse speed, pressure, water flow, temperatures |
| `scaling.hopper_fill_pct_per_s` / `hopper_draw_pct_per_s` | `8` / `4` | pump hopper: filled by the mixer, emptied by the pump at full speed |
| `scaling.wet_probe_level_pct` | `70` | hopper level where the wet material probe is loaded |
| `scaling.local_water_setpoint` / `water_setpoint_step` | `1000` / `10` | local mode water set value (l/h) and −/+ step |
| `data_dir` | `data` | log folder (`simulator.log`, UTF-8, rotating) |

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt    # Windows: .venv\Scripts\pip ...
.venv/bin/python -m pytest
```

Covered: all 97 nodes with correct names and types (and, if the PLC repo is
next to this repo, a cross-check against `fbMixerOpcUaClient` that fails when
the PLC node table changes), PLC-written nodes writable, status nodes
read-only, live bit, heartbeat timeout, start/stop in auto mode, reverse run,
every alarm scenario and reset, manual mode, pump hopper / wet probe cycle,
control panel (on/off, selectors, pump, mixer, water, display).

## Layout

```
simulator/
  __main__.py      python -m simulator: starts OPC UA server + web UI (--no-ui: server only)
  tags.py          the tag table (single source of truth)
  opcua_server.py  address space from tags.py, client writes -> model
  model.py         auto-mode logic, control panel logic, alarm scenarios, error numbers
  ui.py            NiceGUI page
  panel.py         control panel section of the page
  config.py        config defaults + YAML loading
config.yaml
tests/
deploy/            run.sh, run.ps1, run.bat, systemd unit, NETWORK.md,
                   build_exe.py + simulator_exe.py (standalone executable)
```

The supplier documentation (`sourceDocuments/`) is not part of the repository.
