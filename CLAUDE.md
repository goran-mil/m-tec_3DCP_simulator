# m-tec_3DCP_simulator

Mock of the OPC UA server in the m-tec duo-mix 3DCP+ concrete mixer/pump
(a CODESYS controller, "B-Fortis CC-Slim S04"). It lets us test the OPC UA
communication of the concrete printing cell PLC
(`../tc3-ConcretePrintingCell-Plc`, FB `fbMixerOpcUaClient`) without the real
mixer.

This is a side project in the ConcretePrintingCell workspace. It is plain
Python, not TwinCAT. TcKit is not needed here.

## Goals

1. **Mock OPC UA server** that looks like the real mixer to the PLC: same
   endpoint, namespace URI, node IDs and data types. The PLC must connect and
   exchange data without any change on the PLC side.
2. **Web UI** (browser, served from the same Python process) that:
   - shows the live value of **every** OPC UA tag, grouped like the PLC node
     table (heartbeat/control, spare outputs, communication, error/alarm,
     machine status, actual values, probes, lights, local control, spare
     inputs, runtimes), and marks which tags the PLC writes;
   - lets me set any tag manually (bools as toggles, numbers as inputs);
   - has buttons to trigger alarms/fault scenarios and to reset them;
   - shows whether a client is connected and whether the PLC heartbeat
     (`Livebit2machine`) is alive.
3. **Auto mode** (toggle in the UI): the simulator behaves like a simple
   mixer and sends plausible values back. Physics is NOT important. Keep it
   simple, readable state logic. **Manual mode**: nothing changes unless I
   set it in the UI (except the live bit, which can be switched on/off).
4. Runs on **Linux (Raspberry Pi or other small PC) and Windows 11**,
   connected to the PLC network in place of the real mixer. Both platforms
   are first-class targets, not "Linux plus a dev fallback".

Keep it small. Don't add features I didn't ask for; suggest them instead.

## Stack

- Python 3.11+ (Raspberry Pi OS Bookworm ships 3.11; on Windows use the
  python.org installer or `py` launcher).
- OPC UA server: `asyncua` (FreeOpcUa).
- Web UI: `NiceGUI` (runs on asyncio, so the OPC UA server, the simulation
  loop and the UI share one event loop and one process). Don't switch
  framework without asking me.
- Config: one YAML/TOML file for ports, bind address, timing, scaling.
- Tests: `pytest` + `pytest-asyncio`, using an `asyncua` client against the
  running server.
- Dependencies pinned in `requirements.txt`. Use a venv (`.venv`, in
  `.gitignore`). No compiled extras that are hard to install on a Pi or on
  Windows.

## Cross-platform rules (Linux + Windows 11)

- Pure Python only, no OS-specific code in the simulator itself. If
  something must differ per OS, isolate it in one place and say why.
- Paths with `pathlib`, never hard-coded `/` or `\` separators or absolute
  paths. Config file found relative to the package or given with `--config`.
- No signals/APIs that only exist on one OS (e.g. `loop.add_signal_handler`
  doesn't work on Windows); shut down cleanly on Ctrl+C on both.
- Start the same way on both: `python -m simulator [--config config.yaml]`.
- Provide start helpers for both: `deploy/run.sh` (Linux) and
  `deploy/run.ps1` / `run.bat` (Windows), each creating/using the venv.
- Files written by the simulator (logs, state) use UTF-8 and go to a
  configurable folder; text files in the repo keep their line endings
  (add a `.gitattributes` with `*.sh text eol=lf`).
- Tests must pass on both Linux and Windows.

Suggested layout (adjust if there is a good reason, tell me):

```
m-tec_3DCP_simulator/
  simulator/
    __main__.py      # python -m simulator  -> starts server + UI
    tags.py          # THE tag table (single source of truth)
    opcua_server.py  # builds the address space from tags.py
    model.py         # auto-mode state logic + alarm scenarios
    ui.py            # NiceGUI pages
    config.py
  config.yaml
  tests/
  deploy/            # systemd unit + run.sh (Linux), run.ps1/run.bat +
                     # autostart notes (Windows), network setup notes
  requirements.txt
  README.md
```

## OPC UA interface – must match the real mixer

Reference sources, in priority order:

1. **The PLC client** (what the PLC actually expects – this is what must work):
   - `../tc3-ConcretePrintingCell-Plc/ConcretePrintingCell/POUs/FBs/fbMixerOpcUaClient.TcPOU`
     (`NAMESPACE_URI`, `NODE_ID_PREFIX`, `NODE_NAMES`, `NODE_SIZES`, `WRITE_NODE_INDEXES`)
   - `.../DUTs/typeMixerOpcUaIn.TcDUT` (data type per node, same order as `NODE_NAMES`)
   - `.../DUTs/typeMixerOpcUaOut.TcDUT`
   - `.../GVLs/gvlParameters.TcGVL` (`MIXER_OPCUA_SERVER_URL`)
2. **Supplier interface description**:
   `sourceDocuments/2024-01-19 Schnittstellenbeschreibung OPC-UA duo-mix 3DCP+(D,EN).xlsx`
   (sheet "Englisch": name, direction, range, description).
   `sourceDocuments/OpcUaIntegrationTesting.xlsx` is the same list plus nodes
   found on the real machine but missing from the document.
3. Manuals in `sourceDocuments/` (PDFs) for behaviour and error numbers.

Read these files; never edit them. Never edit anything in the PLC or HMI repo.

Current values (from the PLC, check them again before relying on them):

- Endpoint: `opc.tcp://<ip>:4840`. Real mixer IP: `10.129.4.73`.
- Security policy None, anonymous login (no certificates, no user/password).
- Namespace URI: `CODESYSSPV3/3S/IecVarAccess` (register it; the index is
  resolved by the PLC at runtime, so it does not have to be a fixed number).
- Node IDs are string IDs:
  `ns=<idx>;s=|var|B-Fortis CC-Slim S04.Application.GVL_OPC.<name>`
  e.g. `...GVL_OPC.Livebit2machine`.
- 97 nodes, exactly the names in `NODE_NAMES`. Data types follow
  `typeMixerOpcUaIn`: BOOL -> Boolean, UINT -> UInt16, REAL -> Float.
  A wrong type gives `ERR_READ_SIZE` in the PLC, so types must match exactly.
- The PLC reads all 97 nodes every 200 ms and writes 4:
  `Livebit2machine`, `Remote_start`, `set_value_mixingpump`,
  `set_value_water_flow`. Make every "signal to duo-mix" node writable
  (also the reserve DO/AO, dosing pump, runtimes for reset), the rest
  read-only for clients. The UI can change every node.
- Generate the address space from `tags.py`. Don't hand-write 97 nodes.
  `tags.py` holds per tag: OPC UA name, data type, direction, writable,
  range, unit, group, description (from the supplier list).

Known differences to keep in mind (ask me before "fixing" them):

- The PLC uses `water_control_disable`; the machine list has
  `mixer_water_control_disable`. Use the PLC name; it's fine to also expose
  the other name.
- `Livebit2DuoMix` is deprecated but still read by the PLC. Expose it.
- Supplier ranges say 0-65536 for UInt16 values; clamp to 0-65535.

## Auto mode – intended behaviour (simple)

- `Livebit2extern` toggles every 1 s (1 s high, 1 s low) in both modes
  unless switched off in the UI (to test the PLC's heartbeat supervision).
- Heartbeat watch: if `Livebit2machine` doesn't change for a configurable
  time (default 5 s) while a client is connected, set `TimeoutOPC` and stop
  everything running.
- Default "healthy" state: e-stop ok, safety circuits closed, circuit
  breakers ok, water pressure ok, machine on, relay lock on, remote selected
  (`state_loc_remote` = FALSE), FC selected, remote control connected.
- `Ready_for_operation` = machine on AND remote AND no error AND safety ok.
- Rising edge / TRUE on `Remote_start` while ready: mixing pump (FC), mixer,
  water pump and solenoid valve run (`aut_*`, `state_fc_fwd`, lights).
  `Remote_start` FALSE stops them (optional short reverse run if
  `state_reverse_running` = 1).
- While running: `actual_value_mixingpump` ramps toward
  `set_value_mixingpump`; `actual_value_water_flow` follows
  `set_value_water_flow` with small noise; `actual_value_pressure` roughly
  proportional to pump speed; temperatures drift slowly around a set value;
  `actual_value_water_valve` follows flow; wet material probe loaded;
  runtime counters (hours) count up for the running motors.
- Alarm scenarios (UI buttons): e-stop, FC error, circuit breaker, safety
  circuit mixer / mixing pump open, water pressure low, dry material empty,
  heartbeat timeout. Each sets the matching status bit, `error` = TRUE and
  `error_no`, drops `Ready_for_operation` and stops the drives. "Reset"
  clears it if the cause is gone.
- Error numbers: take them from the manuals in `sourceDocuments/`. If you
  can't find them, use clearly marked placeholder numbers in one place in
  the code and tell me – don't invent "real" codes.
- Scaling (e.g. set value 0-65535 vs Hz) goes in config, not hard-coded.

## Running on the PLC network (Linux or Windows 11)

- Only one of simulator and real mixer may be on the PLC network at a time
  (same IP). Make this clear in the README and in the UI header.
- The simulator PC gets static IP `10.129.4.73` on the PLC-network
  interface. Document how in `deploy/` for both: Linux (NetworkManager
  `nmcli` on Bookworm) and Windows 11 (adapter IPv4 settings or
  `netsh`/PowerShell `New-NetIPAddress`). Don't script changes to my
  network config.
- Windows: document the Windows Defender Firewall inbound rules needed for
  TCP 4840 (OPC UA) and 8080 (web UI).
- OPC UA server binds to `0.0.0.0:4840`, web UI to `0.0.0.0:8080`
  (both configurable). The endpoint URL the server advertises must use the
  IP the PLC connects to (`10.129.4.73`), not `localhost` / hostname,
  otherwise the PLC's UA client may fail after GetEndpoints.
- Autostart: a systemd unit in `deploy/` for Linux; for Windows document a
  simple option (Task Scheduler "at log on"/"at startup"). Autostart is
  optional, manual start must always work.
- For development it must also run on my laptop with a different bind
  address / advertised IP from config.

## Working rules

- Git: if the branch is `main`, create a branch before changing anything.
  I usually commit from Claude Code. From the desktop chat, file deletion is
  off, so git can fail or leave `.lock` files: then stop and tell me, don't
  clean up lock files or retry.
- Don't run the simulator against the real machine network or the machine
  IPC. Test against an `asyncua` client, and against the PLC on the local
  runtime (`127.0.0.1.1.1`) only when I ask.
- The simulator writes nothing to the PLC; it is only a server. Never
  change PLC/HMI code or safety logic from this repo.
- Keep code simple and commented; English for code, comments and README.
- Add/maintain tests for: all 97 nodes exist with correct names and types,
  PLC-written nodes are writable, live bit toggles, heartbeat timeout, start/
  stop in auto mode, each alarm scenario and reset.
- Keep `README.md` up to date (install on Pi, run, config, UI overview).
