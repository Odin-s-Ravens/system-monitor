"""SQLite storage for historical metrics."""

import sqlite3
import time
import config


def init_db():
    """Create the metrics table if it doesn't exist."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp REAL NOT NULL,
            cpu_percent REAL,
            cpu_freq_mhz REAL,
            load_1 REAL,
            load_5 REAL,
            load_15 REAL,
            mem_used_mb REAL,
            mem_percent REAL,
            swap_used_mb REAL,
            swap_percent REAL,
            disk_used_gb REAL,
            disk_percent REAL,
            net_bytes_sent INTEGER,
            net_bytes_recv INTEGER,
            cpu_temp REAL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_metrics_timestamp ON metrics(timestamp)
    """)

    # Migrate older databases: add columns introduced after the first release
    existing = {row[1] for row in conn.execute("PRAGMA table_info(metrics)")}
    for col, coltype in (
        ("disk_read_bps", "INTEGER"),
        ("disk_write_bps", "INTEGER"),
        ("throttle_flags", "INTEGER"),
    ):
        if col not in existing:
            conn.execute(f"ALTER TABLE metrics ADD COLUMN {col} {coltype}")

    # Per-backend history: processes listening on ports and containers alike
    conn.execute("""
        CREATE TABLE IF NOT EXISTS backend_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp REAL NOT NULL,
            key TEXT NOT NULL,
            name TEXT,
            cpu_percent REAL,
            mem_mb REAL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_backend_key_ts
        ON backend_metrics(key, timestamp)
    """)
    conn.commit()
    conn.close()


def store_snapshot(snap):
    """Store a metrics snapshot in the database."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.execute(
        """INSERT INTO metrics
           (timestamp, cpu_percent, cpu_freq_mhz, load_1, load_5, load_15,
            mem_used_mb, mem_percent, swap_used_mb, swap_percent,
            disk_used_gb, disk_percent, net_bytes_sent, net_bytes_recv, cpu_temp,
            disk_read_bps, disk_write_bps, throttle_flags)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            snap["timestamp"],
            snap["cpu_percent"],
            snap["cpu_freq_mhz"],
            snap["load_1"],
            snap["load_5"],
            snap["load_15"],
            snap["mem_used_mb"],
            snap["mem_percent"],
            snap["swap_used_mb"],
            snap["swap_percent"],
            snap["disk_used_gb"],
            snap["disk_percent"],
            snap["net_bytes_sent"],
            snap["net_bytes_recv"],
            snap["cpu_temp"],
            snap.get("disk_read_bps", 0),
            snap.get("disk_write_bps", 0),
            snap.get("throttle_flags"),
        ),
    )
    conn.commit()
    conn.close()


def store_backend_snapshot(rows):
    """Store one history row per backend.

    Each row: (key, name, cpu_percent, mem_mb).
    """
    if not rows:
        return
    now = time.time()
    conn = sqlite3.connect(config.DB_PATH)
    conn.executemany(
        """INSERT INTO backend_metrics (timestamp, key, name, cpu_percent, mem_mb)
           VALUES (?, ?, ?, ?, ?)""",
        [(now, key, name, cpu, mem) for key, name, cpu, mem in rows],
    )
    conn.commit()
    conn.close()


def get_backend_history(key, hours=1):
    """Get CPU/memory history for one backend, downsampled to ~300 points."""
    since = time.time() - (hours * 3600)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    count = conn.execute(
        "SELECT COUNT(*) FROM backend_metrics WHERE key = ? AND timestamp >= ?",
        (key, since),
    ).fetchone()[0]

    if count > 300:
        step = count // 300
        rows = conn.execute(
            """SELECT * FROM (
                SELECT timestamp, cpu_percent, mem_mb,
                       ROW_NUMBER() OVER (ORDER BY timestamp) AS rn
                FROM backend_metrics WHERE key = ? AND timestamp >= ?
            ) WHERE rn % ? = 0 ORDER BY timestamp""",
            (key, since, step),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT timestamp, cpu_percent, mem_mb FROM backend_metrics
               WHERE key = ? AND timestamp >= ? ORDER BY timestamp""",
            (key, since),
        ).fetchall()

    conn.close()
    return [{"timestamp": r["timestamp"], "cpu_percent": r["cpu_percent"],
             "mem_mb": r["mem_mb"]} for r in rows]


def cleanup_old_data():
    """Remove data older than the retention period."""
    cutoff = time.time() - (config.HISTORY_RETENTION_HOURS * 3600)
    conn = sqlite3.connect(config.DB_PATH)
    conn.execute("DELETE FROM metrics WHERE timestamp < ?", (cutoff,))
    conn.execute("DELETE FROM backend_metrics WHERE timestamp < ?", (cutoff,))
    conn.execute("PRAGMA optimize")
    conn.commit()
    conn.close()


def get_history(hours=1):
    """Get historical metrics for the given time range.

    Automatically downsamples to ~300 points max for performance.
    """
    since = time.time() - (hours * 3600)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Count total rows in range
    count = conn.execute(
        "SELECT COUNT(*) FROM metrics WHERE timestamp >= ?", (since,)
    ).fetchone()[0]

    # Downsample if too many points: pick every Nth row
    if count > 300:
        step = count // 300
        rows = conn.execute(
            """SELECT * FROM (
                SELECT *, ROW_NUMBER() OVER (ORDER BY timestamp) AS rn
                FROM metrics WHERE timestamp >= ?
            ) WHERE rn % ? = 0 ORDER BY timestamp""",
            (since, step),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM metrics WHERE timestamp >= ? ORDER BY timestamp",
            (since,),
        ).fetchall()

    conn.close()
    return [dict(r) for r in rows]
