#!/bin/bash
set -e

echo "=== Pi System Monitor Setup ==="

# Detect current user and directory
INSTALL_DIR="$(cd "$(dirname "$0")" && pwd)"
CURRENT_USER="${SUDO_USER:-$USER}"

echo "Install directory: $INSTALL_DIR"
echo "User: $CURRENT_USER"

# Verify Python 3 is available
if ! command -v python3 &> /dev/null; then
    echo "Error: python3 is required but not installed."
    exit 1
fi

echo "Using: $(python3 --version)"
echo "No external dependencies needed — pure Python stdlib."

# Generate systemd service file with correct paths
echo "Setting up systemd service..."
cat > /tmp/pi-monitor.service << EOF
[Unit]
Description=Pi System Monitor Dashboard
After=network.target

[Service]
Type=simple
User=$CURRENT_USER
WorkingDirectory=$INSTALL_DIR
ExecStart=/usr/bin/python3 server.py
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

sudo mv /tmp/pi-monitor.service /etc/systemd/system/pi-monitor.service
sudo systemctl daemon-reload
sudo systemctl enable pi-monitor
sudo systemctl start pi-monitor

echo ""
echo "=== Setup Complete ==="
echo "Dashboard is running at: http://$(hostname -I | awk '{print $1}'):8080"
echo ""
echo "Useful commands:"
echo "  sudo systemctl status pi-monitor   # Check status"
echo "  sudo systemctl restart pi-monitor  # Restart"
echo "  sudo systemctl stop pi-monitor     # Stop"
echo "  sudo journalctl -u pi-monitor -f   # View logs"
