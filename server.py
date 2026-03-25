"""Lightweight async web server for the monitoring dashboard."""

import asyncio
import json
import os
import time

from aiohttp import web

import collector
import config
import storage

# Cache the latest snapshot in memory to avoid re-collecting on every request
_latest_snapshot = {}


async def collect_loop():
    """Background task: collect metrics at regular intervals."""
    # Prime the CPU percent measurement (first call always returns 0)
    import psutil
    psutil.cpu_percent(interval=None)

    cleanup_counter = 0
    while True:
        snap = collector.collect_snapshot()
        _latest_snapshot.update(snap)
        storage.store_snapshot(snap)

        # Cleanup old data every ~100 cycles (~8 min at 5s interval)
        cleanup_counter += 1
        if cleanup_counter >= 100:
            storage.cleanup_old_data()
            cleanup_counter = 0

        await asyncio.sleep(config.COLLECT_INTERVAL)


async def handle_index(request):
    """Serve the dashboard HTML."""
    path = os.path.join(os.path.dirname(__file__), "static", "index.html")
    return web.FileResponse(path)


async def handle_current(request):
    """Return current system metrics as JSON."""
    if not _latest_snapshot:
        return web.json_response({"error": "collecting"}, status=503)

    # Add uptime
    data = dict(_latest_snapshot)
    data["uptime_seconds"] = time.time() - data.get("boot_time", time.time())
    return web.json_response(data)


async def handle_history(request):
    """Return historical metrics as JSON."""
    try:
        hours = float(request.query.get("hours", "1"))
    except ValueError:
        hours = 1
    hours = max(0.1, min(hours, config.HISTORY_RETENTION_HOURS))
    data = storage.get_history(hours)
    return web.json_response(data)


async def start_background_tasks(app):
    app["collector"] = asyncio.ensure_future(collect_loop())


async def cleanup_background_tasks(app):
    app["collector"].cancel()
    try:
        await app["collector"]
    except asyncio.CancelledError:
        pass


def create_app():
    app = web.Application()
    app.on_startup.append(start_background_tasks)
    app.on_cleanup.append(cleanup_background_tasks)

    app.router.add_get("/", handle_index)
    app.router.add_get("/api/current", handle_current)
    app.router.add_get("/api/history", handle_history)

    # Serve static files
    static_dir = os.path.join(os.path.dirname(__file__), "static")
    app.router.add_static("/static/", static_dir)

    return app


if __name__ == "__main__":
    storage.init_db()
    app = create_app()
    print(f"Starting Pi Monitor on http://{config.HOST}:{config.PORT}")
    web.run_app(app, host=config.HOST, port=config.PORT, print=None)
