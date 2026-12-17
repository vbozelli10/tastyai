"""Stand-ins for the image service, and real PNG files of any size (add-recipe-image D15).

Nothing here spends credit: the image function is given `Service().transport` in
place of the network.
"""

from __future__ import annotations

import asyncio
import base64
import struct
import zlib
from typing import Any

import httpx

from tastyai.agents.image import ImageResult

KEY = "test-key-not-real"


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width: int = 768, height: int = 576) -> bytes:
    """A real PNG file of the given size: one shade of grey."""
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)  # 8-bit greyscale
    rows = (b"\x00" + b"\x80" * width) * height
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(rows)) + _chunk(b"IEND", b"")


def picture(data: bytes | None = None, cost: float | None = 0.008) -> httpx.Response:
    """The image service's answer with one picture."""
    body: dict[str, Any] = {
        "created": 1,
        "data": [{"b64_json": base64.b64encode(png() if data is None else data).decode(), "media_type": "image/png"}],
    }
    if cost is not None:
        body["usage"] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cost": cost}
    return httpx.Response(200, json=body)


def error(status: int, message: str = "it failed", **metadata: Any) -> httpx.Response:
    return httpx.Response(status, json={"error": {"message": message, "metadata": metadata}})


NETWORK_ERROR = httpx.ConnectError("connection refused")
NEVER = "never answers"


class Service:
    """Stands in for the image service: records each request and gives the next prepared answer.

    An answer is a response, an exception to raise, or NEVER. With none left, it answers with a picture.
    """

    def __init__(self, *answers: Any):
        self.answers, self.requests = list(answers), []
        self.transport = httpx.MockTransport(self._handle)

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else picture()
        if isinstance(answer, str) and answer == NEVER:
            await asyncio.sleep(3600)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def body(self, index: int = 0) -> dict[str, Any]:
        import json

        return json.loads(self.requests[index].content)


class StubIllustrator:
    """Stands in for the image function in conversation tests: records each record it is asked for."""

    def __init__(self, *results: ImageResult, delay: float = 0.0):
        self.results, self.records, self.delay = list(results), [], delay
        self.started: list[float] = []
        self.ended: list[float] = []

    async def __call__(self, record: dict[str, Any]) -> ImageResult:
        loop = asyncio.get_running_loop()
        self.started.append(loop.time())
        self.records.append(record)
        if self.delay:
            await asyncio.sleep(self.delay)
        self.ended.append(loop.time())
        if self.results:
            return self.results.pop(0)
        return generated(f"/images/{record['id']}.png")


def generated(path: str = "/images/recipe.png", cost: float | None = 0.008) -> ImageResult:
    return ImageResult(
        status="generated", path=path, model="test/image-model", width=768, height=576, requests=1, seconds=2.5, cost_usd=cost
    )


def reused(path: str = "/images/recipe.png") -> ImageResult:
    return ImageResult(status="reused", path=path, model="test/image-model", width=768, height=576)


def failed(reason: str = "provider", detail: str = "it failed") -> ImageResult:
    return ImageResult(status="failed", model="test/image-model", requests=2, seconds=1.0, reason=reason, detail=detail)
