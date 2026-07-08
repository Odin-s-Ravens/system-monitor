"""Collects system metrics by reading directly from /proc and /sys.

Zero dependencies — pure Python stdlib. Works on any Linux system.
"""

import os
import shutil
import socket
import subprocess
import time

_prev_cpu = None
_prev_cores = None
_prev_net = None
_prev_net_time = None
_prev_disk = None
_prev_disk_time = None
_vcgencmd = shutil.which("vcgencmd")
_sysinfo = None


def _read_file(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except (FileNotFoundError, PermissionError):
        return None


def _parse_cpu_line(parts):
    """Return (idle, total) jiffies from a /proc/stat cpu line."""
    # user, nice, system, idle, iowait, irq, softirq, steal
    vals = list(map(int, parts[1:9]))
    idle = vals[3] + vals[4]
    return idle, sum(vals)


def _usage_from_delta(cur, prev):
    d_total = cur[1] - prev[1]
    d_idle = cur[0] - prev[0]
    if d_total <= 0:
        return 0.0
    return round((1.0 - d_idle / d_total) * 100, 1)


def _get_cpu_usage():
    """Calculate total and per-core CPU usage % from /proc/stat deltas."""
    global _prev_cpu, _prev_cores
    raw = _read_file("/proc/stat")
    if not raw:
        return 0.0, []

    total_cur = None
    cores_cur = {}
    for line in raw.split("\n"):
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "cpu":
            total_cur = _parse_cpu_line(parts)
        elif parts[0].startswith("cpu"):
            cores_cur[parts[0]] = _parse_cpu_line(parts)

    if total_cur is None:
        return 0.0, []

    if _prev_cpu is None:
        _prev_cpu, _prev_cores = total_cur, cores_cur
        return 0.0, [0.0] * len(cores_cur)

    usage = _usage_from_delta(total_cur, _prev_cpu)
    per_core = [
        _usage_from_delta(cores_cur[k], _prev_cores[k])
        for k in sorted(cores_cur, key=lambda c: int(c[3:]))
        if k in _prev_cores
    ]
    _prev_cpu, _prev_cores = total_cur, cores_cur
    return usage, per_core


def _get_cpu_freq():
    """Read current CPU frequency in MHz."""
    raw = _read_file("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
    if raw:
        return round(int(raw) / 1000)
    # Fallback: /proc/cpuinfo
    info = _read_file("/proc/cpuinfo")
    if info:
        for line in info.split("\n"):
            if line.startswith("cpu MHz"):
                return round(float(line.split(":")[1].strip()))
    return None


def _get_cpu_count():
    """Get number of CPU cores."""
    try:
        return os.cpu_count() or 1
    except Exception:
        return 1


def _get_cpu_temp():
    """Read CPU temperature."""
    # Raspberry Pi thermal zone
    raw = _read_file("/sys/class/thermal/thermal_zone0/temp")
    if raw:
        return round(int(raw) / 1000, 1)
    # Try hwmon
    hwmon_base = "/sys/class/hwmon"
    try:
        for entry in os.listdir(hwmon_base):
            temp_file = os.path.join(hwmon_base, entry, "temp1_input")
            raw = _read_file(temp_file)
            if raw:
                return round(int(raw) / 1000, 1)
    except (FileNotFoundError, PermissionError):
        pass
    return None


def _get_throttled():
    """Read the Pi firmware throttle bitmask.

    Bits: 0=under-voltage, 1=freq capped, 2=throttled, 3=soft temp limit;
    bits 16-19 are the same conditions having occurred since boot.
    Returns the int bitmask, or None if unavailable (non-Pi hardware).
    """
    if _vcgencmd:
        try:
            out = subprocess.run(
                [_vcgencmd, "get_throttled"],
                capture_output=True, text=True, timeout=3,
            ).stdout.strip()
            # Format: "throttled=0x50000"
            if "=" in out:
                return int(out.split("=")[1], 16)
        except (subprocess.TimeoutExpired, ValueError, OSError):
            pass
    raw = _read_file("/sys/devices/platform/soc/soc:firmware/get_throttled")
    if raw:
        try:
            return int(raw, 16)
        except ValueError:
            pass
    return None


def _find_root_disk():
    """Pick the primary block device (SD card, USB disk, or NVMe)."""
    raw = _read_file("/proc/diskstats")
    if not raw:
        return None
    names = [line.split()[2] for line in raw.split("\n") if len(line.split()) >= 3]
    for prefix in ("mmcblk0", "nvme0n1", "sda", "vda"):
        if prefix in names:
            return prefix
    return None


def _get_disk_io():
    """Read disk I/O rates (bytes/sec) for the root device from /proc/diskstats."""
    global _prev_disk, _prev_disk_time
    dev = _find_root_disk()
    raw = _read_file("/proc/diskstats") if dev else None
    if not raw:
        return {"disk_read_bps": 0, "disk_write_bps": 0}

    read_bytes = write_bytes = 0
    for line in raw.split("\n"):
        parts = line.split()
        if len(parts) >= 10 and parts[2] == dev:
            # Fields after name: reads, reads merged, sectors read,
            # ms reading, writes, writes merged, sectors written, ...
            read_bytes = int(parts[5]) * 512
            write_bytes = int(parts[9]) * 512
            break

    now = time.time()
    read_bps = write_bps = 0
    if _prev_disk is not None and _prev_disk_time is not None:
        dt = now - _prev_disk_time
        if dt > 0:
            read_bps = max(0, round((read_bytes - _prev_disk[0]) / dt))
            write_bps = max(0, round((write_bytes - _prev_disk[1]) / dt))
    _prev_disk = (read_bytes, write_bytes)
    _prev_disk_time = now

    return {"disk_read_bps": read_bps, "disk_write_bps": write_bps}


def _get_proc_counts():
    """Read runnable/total process counts from /proc/loadavg."""
    raw = _read_file("/proc/loadavg")
    if raw:
        parts = raw.split()
        if len(parts) >= 4 and "/" in parts[3]:
            running, total = parts[3].split("/")
            return int(running), int(total)
    return 0, 0


def get_sysinfo():
    """Static system info, collected once and cached."""
    global _sysinfo
    if _sysinfo is not None:
        return _sysinfo
    model = _read_file("/proc/device-tree/model")
    if model:
        model = model.replace("\x00", "").strip()
    uname = os.uname()
    _sysinfo = {
        "model": model,
        "hostname": socket.gethostname(),
        "kernel": uname.release,
        "arch": uname.machine,
        "cpu_count": _get_cpu_count(),
    }
    return _sysinfo


def _get_memory():
    """Parse /proc/meminfo for RAM and swap stats."""
    raw = _read_file("/proc/meminfo")
    if not raw:
        return {}
    info = {}
    for line in raw.split("\n"):
        if ":" in line:
            key, val = line.split(":", 1)
            # Value is in kB
            parts = val.strip().split()
            info[key.strip()] = int(parts[0])

    mem_total = info.get("MemTotal", 0)
    mem_available = info.get("MemAvailable", info.get("MemFree", 0))
    mem_used = mem_total - mem_available
    swap_total = info.get("SwapTotal", 0)
    swap_free = info.get("SwapFree", 0)
    swap_used = swap_total - swap_free

    return {
        "mem_total_mb": round(mem_total / 1024, 1),
        "mem_used_mb": round(mem_used / 1024, 1),
        "mem_percent": round(mem_used / mem_total * 100, 1) if mem_total else 0,
        "swap_total_mb": round(swap_total / 1024, 1),
        "swap_used_mb": round(swap_used / 1024, 1),
        "swap_percent": round(swap_used / swap_total * 100, 1) if swap_total else 0,
    }


def _get_disk():
    """Get disk usage for root filesystem."""
    try:
        st = os.statvfs("/")
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = total - free
        return {
            "disk_total_gb": round(total / 1073741824, 2),
            "disk_used_gb": round(used / 1073741824, 2),
            "disk_percent": round(used / total * 100, 1) if total else 0,
        }
    except OSError:
        return {"disk_total_gb": 0, "disk_used_gb": 0, "disk_percent": 0}


def _get_network():
    """Read network I/O from /proc/net/dev and compute rates."""
    global _prev_net, _prev_net_time
    raw = _read_file("/proc/net/dev")
    if not raw:
        return {"net_bytes_sent": 0, "net_bytes_recv": 0, "net_rate_sent": 0, "net_rate_recv": 0}

    total_recv = 0
    total_sent = 0
    for line in raw.split("\n")[2:]:  # skip header lines
        line = line.strip()
        if not line or line.startswith("lo:"):
            continue
        parts = line.split()
        if len(parts) >= 10:
            total_recv += int(parts[1])
            total_sent += int(parts[9])

    now = time.time()
    rate_sent = 0
    rate_recv = 0
    if _prev_net is not None and _prev_net_time is not None:
        dt = now - _prev_net_time
        if dt > 0:
            rate_sent = round((total_sent - _prev_net[0]) / dt)
            rate_recv = round((total_recv - _prev_net[1]) / dt)

    _prev_net = (total_sent, total_recv)
    _prev_net_time = now

    return {
        "net_bytes_sent": total_sent,
        "net_bytes_recv": total_recv,
        "net_rate_sent": max(0, rate_sent),
        "net_rate_recv": max(0, rate_recv),
    }


def _get_load_avg():
    """Read load averages from /proc/loadavg."""
    raw = _read_file("/proc/loadavg")
    if raw:
        parts = raw.split()
        return round(float(parts[0]), 2), round(float(parts[1]), 2), round(float(parts[2]), 2)
    return 0.0, 0.0, 0.0


def _get_boot_time():
    """Read boot time from /proc/stat."""
    raw = _read_file("/proc/stat")
    if raw:
        for line in raw.split("\n"):
            if line.startswith("btime"):
                return int(line.split()[1])
    return int(time.time())


def collect_snapshot():
    """Collect a single snapshot of all system metrics."""
    mem = _get_memory()
    disk = _get_disk()
    disk_io = _get_disk_io()
    net = _get_network()
    load1, load5, load15 = _get_load_avg()
    cpu_percent, cpu_per_core = _get_cpu_usage()
    procs_running, procs_total = _get_proc_counts()

    return {
        "timestamp": time.time(),
        "cpu_percent": cpu_percent,
        "cpu_per_core": cpu_per_core,
        "cpu_freq_mhz": _get_cpu_freq(),
        "cpu_count": _get_cpu_count(),
        "cpu_temp": _get_cpu_temp(),
        "load_1": load1,
        "load_5": load5,
        "load_15": load15,
        "mem_total_mb": mem.get("mem_total_mb", 0),
        "mem_used_mb": mem.get("mem_used_mb", 0),
        "mem_percent": mem.get("mem_percent", 0),
        "swap_total_mb": mem.get("swap_total_mb", 0),
        "swap_used_mb": mem.get("swap_used_mb", 0),
        "swap_percent": mem.get("swap_percent", 0),
        "disk_total_gb": disk.get("disk_total_gb", 0),
        "disk_used_gb": disk.get("disk_used_gb", 0),
        "disk_percent": disk.get("disk_percent", 0),
        "disk_read_bps": disk_io["disk_read_bps"],
        "disk_write_bps": disk_io["disk_write_bps"],
        "throttle_flags": _get_throttled(),
        "procs_running": procs_running,
        "procs_total": procs_total,
        "net_bytes_sent": net["net_bytes_sent"],
        "net_bytes_recv": net["net_bytes_recv"],
        "net_rate_sent": net["net_rate_sent"],
        "net_rate_recv": net["net_rate_recv"],
        "boot_time": _get_boot_time(),
    }
