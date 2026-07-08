# Pi System Monitor

A lightweight, real-time monitoring dashboard for a Raspberry Pi that hosts dev backends. Tracks system health *and* every server running on the Pi — bare processes listening on ports and Podman containers alike — with 72 h of history.

## Features

- **System metrics**: CPU (total + per core), memory, swap, disk usage, disk I/O, network throughput, temperature, load average
- **Pi health**: under-voltage and throttling detection via the firmware (`vcgencmd get_throttled`) — a warning badge appears only when something is wrong
- **Backend tracking**: every process listening on a TCP port and every Podman container, with live CPU/RAM and per-backend history charts — see exactly how heavy each dev server is over time
- **Minimal UI**: one compact screen; click any stat tile or backend row to expand its history chart. Hand-rolled SVG charts, zero external resources — works with no internet access on the LAN
- **Lightweight**: pure Python stdlib on the server, ~15 MB RAM, SQLite storage with automatic 72 h cleanup
- **Runs 24/7**: installs as a systemd service with auto-restart

## Quick Start

```bash
# Clone to your Pi
git clone <repo-url> ~/system-monitor
cd ~/system-monitor

# Run setup (no dependencies to install — pure Python!)
chmod +x setup.sh
./setup.sh
```

Open `http://<your-pi-ip>/` in your browser (the service runs as root on port 80).

## Manual Run (without systemd)

```bash
sudo python3 server.py   # root needed for port 80 and to inspect other users' processes
```

## Configuration

Edit `config.py` to change:

| Setting | Default | Description |
|---------|---------|-------------|
| `PORT` | 80 | Web server port |
| `COLLECT_INTERVAL` | 5s | How often system metrics are sampled |
| `POLL_INTERVAL_MS` | 3000ms | Frontend refresh rate |
| `HISTORY_RETENTION_HOURS` | 72h | How long data is kept |

Backends (processes + containers) are sampled every 3rd cycle (~15 s).

## API

| Endpoint | Returns |
|----------|---------|
| `/api/current` | Latest snapshot: all system metrics + static system info |
| `/api/history?hours=N` | System metrics history (downsampled to ~300 points) |
| `/api/backends` | Live list: `{processes: [...], containers: [...]}` |
| `/api/backend_history?key=K&hours=N` | CPU/RAM history for one backend (`proc:<name>:<port>` or `ct:<container>`) |

## Service Management

```bash
sudo systemctl status pi-monitor    # Check status
sudo systemctl restart pi-monitor   # Restart
sudo systemctl stop pi-monitor      # Stop
sudo journalctl -u pi-monitor -f    # View logs
```

## Requirements

- Python 3.7+ (no external packages needed — zero dependencies)
- ~15 MB RAM
- ~30 MB disk (including 72 h of history)
- Root, for port 80 and for mapping listening sockets to processes
