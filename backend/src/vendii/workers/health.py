"""The worker's answer on $PORT, so it can run on Cloud Run as an always-on service (kept free of Redis imports)."""

from __future__ import annotations

import asyncio
import contextlib
import os

from vendii.core.logging import log


async def serve_health(tasks: list[asyncio.Task[None]]) -> asyncio.Server:
    """On Cloud Run a container must answer on $PORT, so the worker runs as a small always-on service: this answers
    every request with 200 and the number of loops still running (nothing else is served)."""

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(reader.readline(), timeout=5)
            alive = sum(1 for t in tasks if not t.done())
            body = f'{{"worker":"ok","loops":{alive}}}'.encode()
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n"
                         + f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
            await writer.drain()
        writer.close()

    port = int(os.environ["PORT"])
    server = await asyncio.start_server(answer, "0.0.0.0", port)  # noqa: S104 - Cloud Run routes to the container
    log.info("worker_health_listening", port=port)
    return server
