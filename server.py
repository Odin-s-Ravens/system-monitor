"""Lightweight HTTP server for the monitoring dashboard.

Uses only Python stdlib — no external dependencies.
"""

import json
import os
import threading
import time
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import collector
import config
import containers
import storage

# Cache the latest snapshot in memory
_latest_snapshot = {}
_latest_containers = []
_lock = threading.Lock()


class MonitorHandler(SimpleHTTPRequestHandler):
    """Handle API requests and serve static files."""

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            self._serve_file("static/index.html", "text/html")
        elif path == "/api/current":
            self._serve_json(self._get_current())
        elif path == "/api/containers":
            with _lock:
                data = list(_latest_containers)
            self._serve_json(data)
        elif path == "/api/history":
            params = parse_qs(parsed.query)
            hours = float(params.get("hours", ["1"])[0])
            hours = max(0.1, min(hours, config.HISTORY_RETENTION_HOURS))
            data = storage.get_history(hours)
            self._serve_json(data)
        elif path.startswith("/static/"):
            # Serve static files
            rel_path = path.lstrip("/")
            base_dir = os.path.dirname(os.path.abspath(__file__))
            file_path = os.path.normpath(os.path.join(base_dir, rel_path))
            # Prevent directory traversal
            if not file_path.startswith(os.path.join(base_dir, "static")):
                self.send_error(403)
                return
            self._serve_file(rel_path, self._guess_type(file_path))
        else:
            self.send_error(404)

    def _get_current(self):
        with _lock:
            if not _latest_snapshot:
                return {"error": "collecting"}
            data = dict(_latest_snapshot)
        data["uptime_seconds"] = time.time() - data.get("boot_time", time.time())
        return data

    def _serve_json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, rel_path, content_type):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        file_path = os.path.join(base_dir, rel_path)
        try:
            with open(file_path, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", len(body))
            self.end_headers()
            self.wfile.write(body)
        except FileNotFoundError:
            self.send_error(404)

    def _guess_type(self, path):
        ext = os.path.splitext(path)[1].lower()
        return {
            ".html": "text/html",
            ".css": "text/css",
            ".js": "application/javascript",
            ".json": "application/json",
            ".png": "image/png",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
        }.get(ext, "application/octet-stream")

    def log_message(self, format, *args):
        """Suppress default request logging to reduce noise."""
        pass


def collect_loop():
    """Background thread: collect metrics at regular intervals."""
    # Prime the CPU usage calculation (first reading is always a baseline)
    collector.collect_snapshot()
    time.sleep(1)

    cleanup_counter = 0
    container_counter = 0
    while True:
        snap = collector.collect_snapshot()
        with _lock:
            _latest_snapshot.update(snap)
        storage.store_snapshot(snap)

        # Collect container stats every 3rd cycle (~15s) to keep overhead low
        container_counter += 1
        if container_counter >= 3:
            try:
                cdata = containers.get_containers()
                with _lock:
                    global _latest_containers
                    _latest_containers = cdata
            except Exception:
                pass
            container_counter = 0

        cleanup_counter += 1
        if cleanup_counter >= 100:
            storage.cleanup_old_data()
            cleanup_counter = 0

        time.sleep(config.COLLECT_INTERVAL)


def main():
    storage.init_db()

    # Start metrics collection in background thread
    t = threading.Thread(target=collect_loop, daemon=True)
    t.start()

    server = HTTPServer((config.HOST, config.PORT), MonitorHandler)
    print(f"Pi Monitor running at http://{config.HOST}:{config.PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
