#!/usr/bin/env python3
"""
Lightweight local HTTP server for Antigravity Prompt Usage Dashboard.
Binds strictly to 127.0.0.1 so opening or refreshing the dashboard
automatically triggers fresh AI analysis without blocking page load.
"""

import json
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ai_analyzer import run_ai_analysis
from tracker import BASE_DIR, load_history, load_settings, sync_recent_transcripts, write_history_js

HOST = "127.0.0.1"
PORT = 8765
DASHBOARD_HTML = BASE_DIR / "dashboard.html"

_analyze_lock = threading.Lock()
_history_lock = threading.Lock()
_last_result = None


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def is_server_running() -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/health", timeout=0.6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return bool(data.get("ok"))
    except Exception:
        return False


def is_port_occupied() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=0.3):
            return True
    except OSError:
        return False


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Keep stdout/stderr quiet when running in background
        pass

    def _send_bytes(self, data: bytes, content_type: str, status: int = 200):
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def _send_json(self, obj: dict, status: int = 200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send_bytes(data, "application/json; charset=utf-8", status)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/dashboard.html"):
            if DASHBOARD_HTML.exists():
                self._send_bytes(DASHBOARD_HTML.read_bytes(), "text/html; charset=utf-8")
            else:
                self._send_bytes(b"dashboard.html not found", "text/plain", 404)
            return

        if path == "/history_data.js":
            with _history_lock:
                try:
                    sync_recent_transcripts(hours=24)
                except Exception:
                    pass
                records = load_history()
                settings = load_settings()
                write_history_js(records, settings)
                js_path = BASE_DIR / "history_data.js"
                content = js_path.read_bytes()
            self._send_bytes(content, "application/javascript; charset=utf-8")
            return

        if path == "/ai_insights.js":
            js_path = BASE_DIR / "ai_insights.js"
            if js_path.exists():
                self._send_bytes(js_path.read_bytes(), "application/javascript; charset=utf-8")
            else:
                self._send_bytes(b"window.ANTIGRAVITY_AI_INSIGHTS = null;\n", "application/javascript; charset=utf-8")
            return

        if path == "/api/health":
            self._send_json({"ok": True})
            return

        self._send_bytes(b"Not Found", "text/plain", 404)

    def do_POST(self):
        global _last_result
        path = self.path.split("?", 1)[0]
        if path == "/api/analyze":
            # Ensure only one AI analysis runs at a time
            with _analyze_lock:
                try:
                    with _history_lock:
                        sync_recent_transcripts(hours=24)
                        write_history_js(load_history(), load_settings())
                    _last_result = run_ai_analysis()
                    self._send_json({"ok": True, "data": _last_result})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, 500)
            return

        self._send_bytes(b"Not Found", "text/plain", 404)


def run_server():
    server = ReusableThreadingHTTPServer((HOST, PORT), DashboardHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def launch_and_open():
    if not is_server_running():
        if is_port_occupied():
            print(f"[ERROR] Port {PORT} sedang dipakai aplikasi lain. Tutup aplikasi tersebut atau ubah PORT di server.py.")
            sys.exit(1)
        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--serve"],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        for _ in range(30):
            if is_server_running():
                break
            time.sleep(0.1)

    url = f"http://{HOST}:{PORT}/?analyze=1"
    print(f"Membuka Antigravity Dashboard di http://{HOST}:{PORT}/ (analisa AI berjalan otomatis)...")
    webbrowser.open(url)


if __name__ == "__main__":
    if "--serve" in sys.argv:
        run_server()
    else:
        launch_and_open()
