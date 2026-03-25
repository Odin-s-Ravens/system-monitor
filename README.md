# Pi System Monitor

A lightweight, real-time system monitoring dashboard designed for Raspberry Pi. Tracks CPU, memory, disk, network, and temperature with historical graphs.

## Features

- **Real-time metrics**: CPU usage, memory, disk, network I/O, temperature, load average
- **Historical graphs**: CPU, memory, temperature, and network over time (up to 72h)
- **Lightweight**: ~15MB RAM footprint, minimal CPU usage
- **Auto-cleanup**: Old data automatically purged after 72 hours
- **Responsive**: Works on desktop and mobile
- **Runs 24/7**: Installs as a systemd service with auto-restart

## Quick Start

```bash
# Clone to your Pi
git clone <repo-url> ~/system-monitor
cd ~/system-monitor

# Run setup (no dependencies to install — pure Python!)
chmod +x setup.sh
./setup.sh
```

Open `http://<your-pi-ip>:8080` in your browser.

## Manual Run (without systemd)

```bash
python3 server.py
```

## Configuration

Edit `config.py` to change:

| Setting | Default | Description |
|---------|---------|-------------|
| `PORT` | 8080 | Web server port |
| `COLLECT_INTERVAL` | 5s | How often metrics are sampled |
| `POLL_INTERVAL_MS` | 3000ms | Frontend refresh rate |
| `HISTORY_RETENTION_HOURS` | 72h | How long data is kept |

## Service Management

```bash
sudo systemctl status pi-monitor    # Check status
sudo systemctl restart pi-monitor   # Restart
sudo systemctl stop pi-monitor      # Stop
sudo journalctl -u pi-monitor -f    # View logs
```

## Requirements

- Python 3.7+ (no external packages needed — zero dependencies)
- ~10MB RAM
- ~20MB disk (including 72h of historical data)
