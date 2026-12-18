"""An image of a recipe (change add-recipe-image).

One function for the orchestrator: give it the catalog record of a recipe, get a
result that names a PNG file. It is a plain function, not an agent and not a tool
(design D1): the moment, the input and the work are fixed.

- `describe`: the description of the picture, written by code from the record (D3, D4).
- `png_size`, `accepted`: the check on what comes back (D8).
- `file_name`: where the image of a recipe is stored, so that it is found again (D7).
- `Illustrator`: the request to OpenRouter's image API, its second try and its time limit (D5, D9).

Nothing here knows about conversations.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import logging
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from tastyai.agents import tracing
from tastyai.data import settings as S

log = logging.getLogger("tastyai.agents")

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"  # the last chunk of every PNG file
_QUOTES = re.compile(r"[\"“”„«»]")
_SPACES = re.compile(r"\s+")
_UNSAFE_IN_FILE_NAME = re.compile(r"[^A-Za-z0-9_-]")


class ImageResult(BaseModel):
    """What asking for one image led to (design D10)."""

    status: Literal["generated", "reused", "failed"]
    path: str | None = None  # the image file; None when no image was made
    model: str = ""
    width: int | None = None
    height: int | None = None
    requests: int = 0  # requests made to the image service; 0 for a reused image
    seconds: float = 0.0
    cost_usd: float | None = None  # as the image service reports it; None when it reports none
    reason: str = ""  # why no image was made: network, provider, no_credit, key_limit, refused, invalid_image, timeout
    detail: str = ""


def image_model_name() -> str:
    """The image model: its own setting, or the default (design D13)."""
    return os.environ.get(S.IMAGE_MODEL_VAR, "").strip() or S.DEFAULT_IMAGE_MODEL


# ---------------------------------------------------------------- the description of the picture (D3, D4)


def clean_title(title: str) -> str:
    """The title as it goes into the description: no quotation marks, one line, at most 80 characters."""
    title = _SPACES.sub(" ", _QUOTES.sub("", title or "")).strip()
    return title[: S.IMAGE_TITLE_MAX_CHARS].strip()


def _is_a_name(name: str) -> bool:
    return (
        0 < len(name) <= S.IMAGE_INGREDIENT_MAX_CHARS
        and any(ch.isalpha() for ch in name)
        and all(ch.isalpha() or ch in " -'" for ch in name)
    )


def ingredient_names(record: dict[str, Any]) -> list[str]:
    """The first different ingredient names of the recipe that are names, in its order."""
    names: list[str] = []
    seen: set[str] = set()
    for name in record.get("ingredient_names") or []:
        name = _SPACES.sub(" ", str(name)).strip()
        if not _is_a_name(name) or name.lower() in seen:
            continue
        seen.add(name.lower())
        names.append(name)
        if len(names) == S.IMAGE_MAX_INGREDIENTS:
            break
    return names


def describe(record: dict[str, Any]) -> str:
    """The description of the picture. The same record always gives the same text.

    Only the title, the ingredient names and a detected cuisine are used: the
    directions and the ingredient lines are the free text of a recipe, written by
    strangers, and never go to the image service.
    """
    title = clean_title(record.get("title") or "")
    dish = f'the finished dish "{title}"' if title else "the finished dish"
    cuisine = ""
    if record.get("cuisine_source") == "scored" and record.get("cuisine"):
        cuisine = f", {str(record['cuisine']).replace('_', ' ').title()} cuisine"
    lines = [f"Appetizing photo of {dish}{cuisine}."]
    names = ingredient_names(record)
    if names:
        lines.append(f"Main ingredients: {', '.join(names)}.")
    lines.append(
        "The dish is served and ready to eat, on a plain table, in natural light, seen from a three-quarter angle."
    )
    lines.append("No text, no letters, no numbers, no logos, no people, no hands.")
    return "\n".join(lines)


# ---------------------------------------------------------------- the check (D8)


def png_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) of a complete PNG file, or None when the bytes are not one.

    The header is read by hand: it is 24 bytes at a fixed place. This does not decode
    the picture, so it cannot say what the picture shows.
    """
    if len(data) < 33 + len(PNG_END) or not data.startswith(PNG_SIGNATURE):
        return None
    if data[12:16] != b"IHDR" or not data.endswith(PNG_END):
        return None
    width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    return (width, height) if width > 0 and height > 0 else None


def accepted(data: bytes) -> tuple[int, int] | None:
    """(width, height) when the bytes are a PNG picture large enough to show, else None."""
    size = png_size(data)
    return size if size and min(size) >= S.IMAGE_MIN_SIDE_PX else None


# ---------------------------------------------------------------- the stored file (D7)


def file_name(recipe_id: str, model: str, description: str) -> str:
    """The file of a recipe's image. Another model, size, shape or description gives another file."""
    key = "\n".join([model, S.IMAGE_RESOLUTION, S.IMAGE_ASPECT_RATIO, description])
    digest = hashlib.sha256(key.encode()).hexdigest()[:10]
    return f"{_UNSAFE_IN_FILE_NAME.sub('_', recipe_id)}-{digest}.png"


def _store(path: Path, data: bytes) -> None:
    """Write under a temporary name, then rename: an interrupted write never leaves half an image."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


# ---------------------------------------------------------------- the request (D5, D9, D10)

_NO_SECOND_TRY = {402: "no_credit", 403: "key_limit"}


def _error_message(response: httpx.Response) -> str:
    try:
        message = response.json()["error"]["message"]
    except Exception:
        message = ""
    return str(message)[:200] if message else f"status {response.status_code}"


def _picture(body: Any) -> bytes | None:
    """The bytes of the first picture of an answer, or None when it holds none."""
    try:
        encoded = body["data"][0]["b64_json"]
        return base64.b64decode(encoded, validate=True) if encoded else None
    except (KeyError, IndexError, TypeError, ValueError, binascii.Error):
        return None


def _cost(body: Any) -> float | None:
    cost = (body.get("usage") or {}).get("cost") if isinstance(body, dict) else None
    return float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None


def _record_image(rec: Any, result: ImageResult) -> None:
    """What the image led to, in the trace of the turn (add-tracing D5). A reused image has no request and no cost."""
    rec.put(
        output=result.path,
        model=result.model or rec.model,
        requests=result.requests,
        cost_usd=result.cost_usd,
        answered=result.status == "generated" or result.cost_usd is not None,  # billed
        image_status=result.status,
    )
    if result.status == "failed":
        rec.fail(f"{result.reason}: {result.detail}" if result.detail else result.reason)


class Illustrator:
    """Makes the image of a recipe, once: `await illustrator(record)` returns an `ImageResult`.

    It never raises. At most `IMAGE_MAX_REQUESTS` requests are made for one image, and
    all the work ends within `deadline_s` seconds.
    """

    def __init__(
        self,
        api_key: str,
        folder: Path,
        model: str | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        deadline_s: float = S.IMAGE_DEADLINE_S,
        on_request: Callable[[], None] | None = None,
    ):
        self._api_key = api_key
        self.folder = Path(folder)
        self.model = model or image_model_name()
        self._transport = transport
        self.deadline_s = deadline_s
        self.on_request = on_request  # called once before the image service is asked; not for a reused image

    def path_for(self, record: dict[str, Any]) -> Path:
        return self.folder / file_name(str(record.get("id") or "recipe"), self.model, describe(record))

    async def __call__(self, record: dict[str, Any]) -> ImageResult:
        started = time.monotonic()
        with tracing.record("image", "recipe-image", model=self.model) as rec:
            try:
                if rec is not None:
                    rec.put(input=describe(record))
                result = await self._illustrate(record, started)
            except Exception as e:  # a failure gives a result, not an error
                log.warning("image of recipe %s failed: %s", record.get("id"), e)
                result = self._failed(started, 0, "error", type(e).__name__)
            if rec is not None:
                _record_image(rec, result)
            return result

    def _failed(self, started: float, requests: int, reason: str, detail: str = "") -> ImageResult:
        return ImageResult(
            status="failed",
            model=self.model,
            requests=requests,
            seconds=round(time.monotonic() - started, 2),
            reason=reason,
            detail=detail,
        )

    async def _illustrate(self, record: dict[str, Any], started: float) -> ImageResult:
        description = describe(record)
        path = self.folder / file_name(str(record.get("id") or "recipe"), self.model, description)

        if path.is_file() and (size := accepted(path.read_bytes())):
            return ImageResult(
                status="reused",
                path=str(path),
                model=self.model,
                width=size[0],
                height=size[1],
                seconds=round(time.monotonic() - started, 2),
            )

        if self.on_request:
            self.on_request()
        payload = {
            "model": self.model,
            "prompt": description,
            "n": 1,
            "resolution": S.IMAGE_RESOLUTION,
            "aspect_ratio": S.IMAGE_ASPECT_RATIO,
            "output_format": S.IMAGE_FORMAT,
            "response_format": "b64_json",  # the picture in the answer itself: no second request to fetch it
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        deadline = started + self.deadline_s
        requests, reason, detail = 0, "timeout", ""

        async with httpx.AsyncClient(transport=self._transport) as client:
            while requests < S.IMAGE_MAX_REQUESTS:
                left = deadline - time.monotonic()
                if left <= 0:
                    reason, detail = "timeout", f"no answer within {self.deadline_s:g} seconds"
                    break
                requests += 1
                asked = time.monotonic()
                try:
                    response = await asyncio.wait_for(
                        client.post(S.IMAGE_API_URL, json=payload, headers=headers, timeout=left), timeout=left
                    )
                except (TimeoutError, httpx.TimeoutException):
                    reason, detail = "timeout", f"no answer within {self.deadline_s:g} seconds"
                    self._log(reason, None, asked)
                    break  # the time is up: no second try
                except httpx.HTTPError as e:
                    reason, detail = "network", type(e).__name__
                    self._log(reason, None, asked)
                    continue

                status = response.status_code
                if status >= 500 or status in (408, 429):
                    reason, detail = "provider", _error_message(response)
                    self._log(reason, None, asked)
                    continue
                if not 200 <= status < 300:  # no credit, a spending limit, a refused or invalid request
                    reason, detail = _NO_SECOND_TRY.get(status, "refused"), _error_message(response)
                    self._log(reason, None, asked)
                    break

                # This request was billed. Whatever it holds, it is not asked for again.
                try:
                    body = response.json()
                except ValueError:
                    body = None
                cost = _cost(body)
                data = _picture(body)
                size = accepted(data) if data else None
                if not size:
                    reason = "invalid_image"
                    detail = "the answer holds no picture" if not data else "the answer is not a PNG picture of the size asked for"
                    self._log(reason, cost, asked)
                    break
                _store(path, data)
                self._log("generated", cost, asked)
                return ImageResult(
                    status="generated",
                    path=str(path),
                    model=self.model,
                    width=size[0],
                    height=size[1],
                    requests=requests,
                    seconds=round(time.monotonic() - started, 2),
                    cost_usd=cost,
                )

        return self._failed(started, requests, reason, detail)

    def _log(self, outcome: str, cost: float | None, asked: float) -> None:
        """One line per request, like the model calls. Never the key, never the picture."""
        log.info(
            "image request: model=%s outcome=%s cost_usd=%s seconds=%.1f",
            self.model,
            outcome,
            "?" if cost is None else f"{cost:g}",
            time.monotonic() - asked,
        )
