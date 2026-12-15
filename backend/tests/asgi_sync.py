"""A synchronous bridge into an in-process ASGI app for the script tests (no sockets).

The scripts under ``scripts/`` are synchronous and speak HTTP. In tests they get this transport
instead, so no real connection is opened. Its event loop is stopped AND closed in ``close``.
"""

import asyncio
import threading
from typing import Any

import httpx


class SyncAsgi:
    def __init__(self, app) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        )
        self.calls: list[tuple[str, str, str | None, Any]] = []

    async def _send(self, method, path, json_body, session):
        headers = {"X-Demo-Session-Id": session} if session else {}
        kwargs = {} if json_body is None else {"json": json_body}
        return await self.client.request(method, path, headers=headers, **kwargs)

    def send(self, method: str, path: str, json_body: Any = None, session: str | None = None):
        """Returns ``(status, body, headers)``."""
        self.calls.append((method, path, session, json_body))
        future = asyncio.run_coroutine_threadsafe(
            self._send(method, path, json_body, session), self.loop
        )
        response = future.result(timeout=30)
        try:
            body = response.json()
        except ValueError:
            body = None
        return response.status_code, body, response.headers  # case-insensitive, like urllib

    def mutating(self) -> list[tuple[str, str]]:
        return [(m, p) for m, p, _, _ in self.calls if m != "GET"]

    def close(self) -> None:
        asyncio.run_coroutine_threadsafe(self.client.aclose(), self.loop).result(timeout=10)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.loop.close()
