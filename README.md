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
- `Ready_for_operation` = machine on AND remote AND no error AND safety ok.
  `state_remote_start_local` = the same in local mode.
- `Remote_start` TRUE while ready: mixing pump (FC), mixer, water pump and
  solenoid valve run (`aut_*`, `state_fc_fwd`, lights). `Remote_start` FALSE
  stops them; if `state_reverse_running` = 1 the pump runs in reverse for
  `running_time_reverse` seconds. `Remote_start` is level-triggered: if it is
  still TRUE after a reset, the mixer starts again.
- While running: `actual_value_mixingpump` ramps to `set_value_mixingpump`;
  `actual_value_water_flow` follows `set_value_water_flow` with small noise
  (0 if `water_control_disable`); pressure is proportional to pump speed;
  control valve % follows flow; temperatures drift slowly; wet material probe
  is loaded; runtime counters (hours) count up.
- **Heartbeat watch:** while a client is connected (or the drives run), if
  `Livebit2machine` does not change for `heartbeat_timeout_s` (5 s), the
  simulator sets `TimeoutOPC`, error 8 and stops the drives. Note: starting the
  mixer from the UI without a PLC therefore stops after 5 s unless you toggle
  `Livebit2machine` by hand or use manual mode.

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
| `scaling.*` | | pump raw range and ramp, pressure, water flow, temperatures |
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
every alarm scenario and reset, manual mode.

## Layout

```
simulator/
  __main__.py      python -m simulator: starts OPC UA server + web UI (--no-ui: server only)
  tags.py          the tag table (single source of truth)
  opcua_server.py  address space from tags.py, client writes -> model
  model.py         auto-mode logic, alarm scenarios, error numbers
  ui.py            NiceGUI page
  config.py        config defaults + YAML loading
config.yaml
tests/
deploy/            run.sh, run.ps1, run.bat, systemd unit, NETWORK.md
```

The supplier documentation (`sourceDocuments/`) is not part of the repository.
