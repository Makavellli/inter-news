"""Windows launcher reuses healthy WebUI and refuses unrelated occupied ports."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "start-webui.ps1"


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell launcher")
@pytest.mark.parametrize("kind", ["webui", "foreign", "unhealthy", "different_version"])
def test_existing_service_is_identified_without_using_proxy(
    kind: str,
    tmp_path: Path,
) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            data: dict[str, object]
            if self.path == "/api/v1/health":
                data = {
                    "status": "failed" if kind == "unhealthy" else "ok",
                    "version": "test",
                    "instance_id": "test-instance",
                }
            else:
                data = {
                    "version": "other" if kind == "different_version" else "test",
                    "database_revision": "0020",
                    "operations": [] if kind == "foreign" else [{"id": "pipeline.run"}],
                }
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        path = str(SCRIPT).replace("'", "''")
        command = (
            "[System.Net.WebRequest]::DefaultWebProxy = "
            "[System.Net.WebProxy]::new('http://127.0.0.1:1'); "
            f"& '{path}' -NoOpen -Port {server.server_port}"
        )
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if kind == "webui":
            assert result.returncode == 0, result.stdout + result.stderr
            assert "already running" in result.stdout
        else:
            assert result.returncode != 0
            assert "unavailable" in result.stdout
        assert "Preparing Python" not in result.stdout, "Occupied ports must not trigger installs"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
