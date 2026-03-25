"""Configuration for the system monitor."""

HOST = "0.0.0.0"
PORT = 8080

# How often to collect metrics (seconds)
COLLECT_INTERVAL = 5

# How often the frontend polls for updates (milliseconds)
POLL_INTERVAL_MS = 3000

# How long to keep historical data (hours)
HISTORY_RETENTION_HOURS = 72

# SQLite database path
DB_PATH = "metrics.db"
