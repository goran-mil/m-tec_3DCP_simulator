# Network setup, firewall and autostart

The simulator replaces the real mixer on the PLC network. The PLC connects to
`opc.tcp://10.129.4.73:4840`, so the simulator PC needs the static IP
**10.129.4.73** on the interface that is connected to the PLC network.

> **Only one of simulator and real mixer may be on the PLC network at a time.**
> Both use 10.129.4.73. Disconnect the mixer's network cable (or power the
> mixer control off) before connecting the simulator, and the other way round.

Nothing here is scripted on purpose: set it up by hand on the PC you use.
Replace the subnet prefix (`/24`) and gateway if your PLC network differs.

## Linux (Raspberry Pi OS Bookworm, NetworkManager)

List the connections and find the one on the PLC-network interface (e.g. `eth0`):

```bash
nmcli connection show
```

Give it the static address (no gateway needed for a closed machine network):

```bash
sudo nmcli connection modify "Wired connection 1" \
    ipv4.method manual ipv4.addresses 10.129.4.73/24
sudo nmcli connection up "Wired connection 1"
ip -4 addr show eth0          # check
```

Back to DHCP: `sudo nmcli connection modify "Wired connection 1" ipv4.method auto ipv4.addresses ""`.

There is normally no firewall active on Raspberry Pi OS. If `ufw` is enabled:
`sudo ufw allow 4840/tcp` and `sudo ufw allow 8080/tcp`.

### Autostart (optional): systemd

See the comments in [mtec-simulator.service](mtec-simulator.service):
copy it to `/etc/systemd/system/`, adjust `User`/paths, then
`sudo systemctl enable --now mtec-simulator`.

## Windows 11

### Static IP

Settings → Network & internet → Ethernet → (adapter) → IP assignment → Edit →
Manual, IPv4 on: IP address `10.129.4.73`, Subnet mask `255.255.255.0`
(prefix 24), gateway empty.

Or in an **administrator** PowerShell (find the adapter name with `Get-NetAdapter`):

```powershell
New-NetIPAddress -InterfaceAlias "Ethernet 2" -IPAddress 10.129.4.73 -PrefixLength 24
# undo:
Remove-NetIPAddress -InterfaceAlias "Ethernet 2" -IPAddress 10.129.4.73
```

or with `netsh` (administrator cmd):

```bat
netsh interface ipv4 set address name="Ethernet 2" static 10.129.4.73 255.255.255.0
rem back to DHCP:
netsh interface ipv4 set address name="Ethernet 2" dhcp
```

### Windows Defender Firewall

Inbound TCP 4840 (OPC UA) and 8080 (web UI) must be allowed. The first start
may show a firewall prompt for `python.exe`; allowing it there works too.
Explicit rules (administrator PowerShell):

```powershell
New-NetFirewallRule -DisplayName "m-tec simulator OPC UA" -Direction Inbound -Protocol TCP -LocalPort 4840 -Action Allow
New-NetFirewallRule -DisplayName "m-tec simulator web UI" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow
# remove again:
Remove-NetFirewallRule -DisplayName "m-tec simulator OPC UA"
Remove-NetFirewallRule -DisplayName "m-tec simulator web UI"
```

Windows puts an unknown, gateway-less network in the **Public** profile.
The rules above apply to all profiles. If you limit them with `-Profile`,
include Public (or set the network to Private in Settings).

### Autostart (optional): Task Scheduler

1. Task Scheduler → Create Task…
2. General: name "m-tec simulator"; "Run only when user is logged on"
   (or "Run whether user is logged on or not" for start at boot).
3. Triggers: New → "At log on" (or "At startup").
4. Actions: New → Start a program:
   - Program: `C:\path\to\m-tec_3DCP_simulator\deploy\run.bat`
   - Start in: `C:\path\to\m-tec_3DCP_simulator`
5. Settings: untick "Stop the task if it runs longer than …".

Run `deploy\run.bat` once by hand first, so the venv is created.
With the standalone executable (see README), use
`C:\path\to\m-tec-simulator\m-tec-simulator.exe` as the program instead.

## Laptop / development

Use a separate config file instead of changing the IP, e.g. `local.yaml`:

```yaml
opcua:
  advertised_host: 127.0.0.1    # or the laptop's IP on the test network
web:
  host: 127.0.0.1
```

and start with `python -m simulator --config local.yaml`.

For a test with the PLC on the local TwinCAT runtime (same PC), the PLC still
connects to `10.129.4.73` (`gvlParameters.MIXER_OPCUA_SERVER_URL`). Without
changing the PLC, add 10.129.4.73 as an extra address on a local adapter (e.g.
the Microsoft KM-TEST Loopback Adapter or an unused Ethernet port) and keep
`advertised_host: 10.129.4.73`.
