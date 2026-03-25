"""Collects system metrics using psutil."""

import time
import psutil


def get_cpu_temp():
    """Read CPU temperature. Works on Raspberry Pi and most Linux systems."""
    try:
        temps = psutil.sensors_temperatures()
        if temps:
            for name in ("cpu_thermal", "cpu-thermal", "coretemp", "soc_thermal"):
                if name in temps:
                    return round(temps[name][0].current, 1)
            first = next(iter(temps.values()))
            if first:
                return round(first[0].current, 1)
    except (AttributeError, StopIteration, IndexError):
        pass
    # Fallback: read directly from sysfs (Raspberry Pi)
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return round(int(f.read().strip()) / 1000, 1)
    except (FileNotFoundError, ValueError):
        return None


def collect_snapshot():
    """Collect a single snapshot of all system metrics."""
    cpu_percent = psutil.cpu_percent(interval=None)
    cpu_freq = psutil.cpu_freq()
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    load1, load5, load15 = psutil.getloadavg()
    boot_time = psutil.boot_time()

    return {
        "timestamp": time.time(),
        "cpu_percent": cpu_percent,
        "cpu_freq_mhz": round(cpu_freq.current, 0) if cpu_freq else None,
        "cpu_count": psutil.cpu_count(),
        "load_1": round(load1, 2),
        "load_5": round(load5, 2),
        "load_15": round(load15, 2),
        "mem_total_mb": round(mem.total / 1048576, 1),
        "mem_used_mb": round(mem.used / 1048576, 1),
        "mem_percent": mem.percent,
        "swap_total_mb": round(swap.total / 1048576, 1),
        "swap_used_mb": round(swap.used / 1048576, 1),
        "swap_percent": swap.percent,
        "disk_total_gb": round(disk.total / 1073741824, 2),
        "disk_used_gb": round(disk.used / 1073741824, 2),
        "disk_percent": disk.percent,
        "net_bytes_sent": net.bytes_sent,
        "net_bytes_recv": net.bytes_recv,
        "cpu_temp": get_cpu_temp(),
        "boot_time": boot_time,
    }
