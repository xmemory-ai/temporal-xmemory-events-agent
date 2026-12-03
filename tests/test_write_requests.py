"""What the two text writes put on the wire, against a local HTTP server: no extraction setting."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from temporalio.testing import ActivityEnvironment

from temporal_xmemory_events_agent.dto.board import BoardWriteInput
from temporal_xmemory_events_agent.dto.targets import MemoryTarget
from temporal_xmemory_events_agent.memory import admin
from temporal_xmemory_events_agent.memory.board_activities import BoardActivities

KEY_ENV = "WIRE_TEST_KEY"


@pytest.fixture
def bodies() -> list[dict[str, Any]]:
    return []


@pytest.fixture
def target(bodies: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> Iterator[MemoryTarget]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            payload = json.dumps({"status": "ok", "items": [{"write_id": "w1"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:  # pyright: ignore[reportImplicitOverride]
            pass

    monkeypatch.setenv(KEY_ENV, "k")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        yield MemoryTarget(name="coordination", instance_id="i", url=url, api_key_env=KEY_ENV)
    finally:
        server.shutdown()
        server.server_close()


async def test_admin_write_sends_no_extraction_setting(target: MemoryTarget, bodies: list[dict[str, Any]]) -> None:
    assert await admin.write_text(target, "a fact") == "w1"
    assert [(body["text"], "extraction_logic" in body) for body in bodies] == [("a fact", False)]


async def test_board_write_sends_no_extraction_setting(target: MemoryTarget, bodies: list[dict[str, Any]]) -> None:
    # A write that an older worker scheduled still carries the ignored field.
    older = BoardWriteInput.model_validate_json('{"text": "a fact", "deep": true}')
    async with BoardActivities(target) as board:
        written = await ActivityEnvironment().run(board.board_write, older)
    assert written.write_id == "w1"
    assert [(body["text"], "extraction_logic" in body) for body in bodies] == [("a fact", False)]
