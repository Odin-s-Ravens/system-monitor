"""Collects Podman container metrics via the podman CLI.

Zero dependencies — uses subprocess to call podman directly.
"""

import json
import shutil
import subprocess


def _run_podman(*args):
    """Run a podman command and return parsed JSON output."""
    podman = shutil.which("podman")
    if not podman:
        return None
    try:
        result = subprocess.run(
            [podman] + list(args),
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return None
        return json.loads(result.stdout) if result.stdout.strip() else None
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        return None


def _parse_size(s):
    """Parse a human-readable size string like '1.5GB' to bytes."""
    if not s or not isinstance(s, str):
        return 0
    s = s.strip().upper()
    multipliers = {"B": 1, "KB": 1024, "MB": 1048576, "GB": 1073741824, "TB": 1099511627776}
    for suffix, mult in sorted(multipliers.items(), key=lambda x: -len(x[0])):
        if s.endswith(suffix):
            try:
                return float(s[: -len(suffix)].strip()) * mult
            except ValueError:
                return 0
    try:
        return float(s)
    except ValueError:
        return 0


def podman_available():
    """Check if podman is installed and accessible."""
    return shutil.which("podman") is not None


def get_containers():
    """Get a list of all containers with their resource usage.

    Returns a list of dicts with container info and stats.
    """
    if not podman_available():
        return []

    # Get running and stopped containers
    ps_data = _run_podman(
        "ps", "-a", "--format", "json"
    )
    if not ps_data:
        return []

    # Get live stats for running containers (--no-stream for a single snapshot)
    stats_data = _run_podman(
        "stats", "--no-stream", "--format", "json"
    )

    # Index stats by container ID
    stats_by_id = {}
    if stats_data:
        for s in stats_data:
            cid = s.get("id", s.get("Id", ""))
            if cid:
                stats_by_id[cid[:12]] = s

    containers = []
    for c in ps_data:
        cid = c.get("Id", c.get("id", ""))[:12]
        name = c.get("Names", c.get("names", ""))
        if isinstance(name, list):
            name = name[0] if name else cid
        image = c.get("Image", c.get("image", ""))
        state = c.get("State", c.get("state", "unknown"))
        status = c.get("Status", c.get("status", ""))
        created = c.get("Created", c.get("created", ""))
        # If created is a timestamp (int/float), leave as-is; otherwise keep string
        if isinstance(created, str) and len(created) > 25:
            created = created[:25]

        stats = stats_by_id.get(cid, {})

        # Parse CPU % — podman stats returns it as a string like "5.23%"
        cpu_str = stats.get("cpu_percent", stats.get("CPU", "0"))
        if isinstance(cpu_str, str):
            cpu_str = cpu_str.replace("%", "").strip()
        try:
            cpu_pct = round(float(cpu_str), 2)
        except (ValueError, TypeError):
            cpu_pct = 0.0

        # Parse memory usage and limit
        mem_usage_str = stats.get("mem_usage", stats.get("MemUsage", "0"))
        mem_pct_str = stats.get("mem_percent", stats.get("MemPerc", "0"))
        if isinstance(mem_pct_str, str):
            mem_pct_str = mem_pct_str.replace("%", "").strip()
        try:
            mem_pct = round(float(mem_pct_str), 2)
        except (ValueError, TypeError):
            mem_pct = 0.0

        # Parse mem usage / limit (e.g. "150.5MB / 1.5GB")
        mem_used_bytes = 0
        mem_limit_bytes = 0
        if isinstance(mem_usage_str, str) and "/" in mem_usage_str:
            parts = mem_usage_str.split("/")
            mem_used_bytes = _parse_size(parts[0])
            mem_limit_bytes = _parse_size(parts[1])

        # Parse net I/O
        net_str = stats.get("net_io", stats.get("NetIO", "0B / 0B"))
        net_in_bytes = 0
        net_out_bytes = 0
        if isinstance(net_str, str) and "/" in net_str:
            parts = net_str.split("/")
            net_in_bytes = _parse_size(parts[0])
            net_out_bytes = _parse_size(parts[1])

        # Parse block I/O
        block_str = stats.get("block_io", stats.get("BlockIO", "0B / 0B"))
        block_in_bytes = 0
        block_out_bytes = 0
        if isinstance(block_str, str) and "/" in block_str:
            parts = block_str.split("/")
            block_in_bytes = _parse_size(parts[0])
            block_out_bytes = _parse_size(parts[1])

        # PIDs
        pids = stats.get("pids", stats.get("PIDs", 0))
        try:
            pids = int(pids)
        except (ValueError, TypeError):
            pids = 0

        containers.append({
            "id": cid,
            "name": name,
            "image": image,
            "state": state.lower(),
            "status": status,
            "cpu_percent": cpu_pct,
            "mem_percent": mem_pct,
            "mem_used_bytes": mem_used_bytes,
            "mem_limit_bytes": mem_limit_bytes,
            "net_in_bytes": net_in_bytes,
            "net_out_bytes": net_out_bytes,
            "block_in_bytes": block_in_bytes,
            "block_out_bytes": block_out_bytes,
            "pids": pids,
        })

    # Sort by CPU usage descending (most resource-hungry first)
    containers.sort(key=lambda c: c["cpu_percent"], reverse=True)
    return containers
