"""On Cloud Run the worker answers on $PORT, so it can run as an always-on service."""

from __future__ import annotations

import asyncio
import socket

from vendii.workers.health import serve_health


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_health_answers_200_with_the_loops_running(monkeypatch) -> None:
    port = _free_port()
    monkeypatch.setenv("PORT", str(port))

    async def go() -> bytes:
        loop = asyncio.create_task(asyncio.sleep(30))
        server = await serve_health([loop])
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        await writer.drain()
        data = await reader.read()
        writer.close()
        server.close()
        loop.cancel()
        return data

    data = asyncio.run(go())
    assert data.startswith(b"HTTP/1.1 200 OK") and b'"loops":1' in data
