"""Tracks processes listening on TCP ports — the dev backends hosted on this Pi.

Zero dependencies — reads /proc directly. Needs root to resolve sockets of
other users' processes (the service already runs as root).
"""

import os
import pwd
import time

# {pid: (cpu_ticks, timestamp)} for CPU% deltas between calls
_prev_ticks = {}

try:
    _CLK_TCK = os.sysconf("SC_CLK_TCK")
    _PAGE_SIZE = os.sysconf("SC_PAGESIZE")
except (ValueError, OSError, AttributeError):
    _CLK_TCK = 100
    _PAGE_SIZE = 4096


def _read_file(path):
    try:
        with open(path) as f:
            return f.read()
    except (FileNotFoundError, PermissionError, ProcessLookupError, OSError):
        return None


def _listen_sockets():
    """Parse /proc/net/tcp and tcp6 for LISTEN sockets → {inode: port}."""
    sockets = {}
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        raw = _read_file(path)
        if not raw:
            continue
        for line in raw.split("\n")[1:]:
            parts = line.split()
            # st (field 3) == 0A means LISTEN; inode is field 9
            if len(parts) >= 10 and parts[3] == "0A":
                try:
                    port = int(parts[1].rsplit(":", 1)[1], 16)
                    inode = int(parts[9])
                except (ValueError, IndexError):
                    continue
                if inode > 0:
                    sockets[inode] = port
    return sockets


def _inode_to_pid(inodes):
    """Scan /proc/<pid>/fd once, mapping socket inodes → owning pid."""
    wanted = {f"socket:[{i}]": i for i in inodes}
    found = {}
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return found
    for pid in pids:
        fd_dir = f"/proc/{pid}/fd"
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(os.path.join(fd_dir, fd))
            except OSError:
                continue
            inode = wanted.get(target)
            if inode is not None:
                found[inode] = int(pid)
        if len(found) == len(inodes):
            break
    return found


def _pid_stat(pid):
    """Read cpu ticks and start time from /proc/<pid>/stat."""
    raw = _read_file(f"/proc/{pid}/stat")
    if not raw:
        return None
    # comm can contain spaces/parens — split after the last ')'
    rest = raw.rsplit(")", 1)[-1].split()
    # rest[0] is field 3 (state); utime=14 → rest[11], stime=15 → rest[12],
    # starttime=22 → rest[19]
    try:
        ticks = int(rest[11]) + int(rest[12])
        starttime = int(rest[19])
    except (IndexError, ValueError):
        return None
    return ticks, starttime


def _pid_rss_mb(pid):
    raw = _read_file(f"/proc/{pid}/statm")
    if not raw:
        return 0.0
    try:
        return round(int(raw.split()[1]) * _PAGE_SIZE / 1048576, 1)
    except (IndexError, ValueError):
        return 0.0


def _pid_user(pid):
    raw = _read_file(f"/proc/{pid}/status")
    if raw:
        for line in raw.split("\n"):
            if line.startswith("Uid:"):
                try:
                    uid = int(line.split()[1])
                    return pwd.getpwuid(uid).pw_name
                except (IndexError, ValueError, KeyError):
                    return line.split()[1] if len(line.split()) > 1 else "?"
    return "?"


def _boot_time():
    raw = _read_file("/proc/stat")
    if raw:
        for line in raw.split("\n"):
            if line.startswith("btime"):
                return int(line.split()[1])
    return int(time.time())


def get_backends():
    """List processes listening on TCP ports with live resource usage.

    Returns dicts: {key, name, cmdline, pid, ports, cpu_percent,
    mem_rss_mb, uptime_seconds, user, is_self}, sorted by CPU desc.
    """
    sockets = _listen_sockets()
    if not sockets:
        _prev_ticks.clear()
        return []

    inode_pids = _inode_to_pid(sockets.keys())

    # Group ports by pid
    ports_by_pid = {}
    for inode, pid in inode_pids.items():
        ports_by_pid.setdefault(pid, set()).add(sockets[inode])

    now = time.time()
    btime = _boot_time()
    self_pid = os.getpid()
    backends = []
    for pid, ports in ports_by_pid.items():
        stat = _pid_stat(pid)
        if stat is None:
            continue  # process exited mid-scan
        ticks, starttime = stat

        cpu_pct = 0.0
        prev = _prev_ticks.get(pid)
        if prev is not None:
            dt = now - prev[1]
            if dt > 0:
                cpu_pct = round((ticks - prev[0]) / _CLK_TCK / dt * 100, 1)
        _prev_ticks[pid] = (ticks, now)

        name = (_read_file(f"/proc/{pid}/comm") or str(pid)).strip()
        cmdline_raw = _read_file(f"/proc/{pid}/cmdline") or ""
        cmdline = cmdline_raw.replace("\x00", " ").strip()[:150]
        sorted_ports = sorted(ports)

        backends.append({
            "key": f"proc:{name}:{sorted_ports[0]}",
            "name": name,
            "cmdline": cmdline,
            "pid": pid,
            "ports": sorted_ports,
            "cpu_percent": max(0.0, cpu_pct),
            "mem_rss_mb": _pid_rss_mb(pid),
            "uptime_seconds": max(0, round(now - (btime + starttime / _CLK_TCK))),
            "user": _pid_user(pid),
            "is_self": pid == self_pid,
        })

    # Drop cache entries for pids that vanished
    live = set(ports_by_pid)
    for pid in list(_prev_ticks):
        if pid not in live:
            del _prev_ticks[pid]

    backends.sort(key=lambda b: b["cpu_percent"], reverse=True)
    return backends
