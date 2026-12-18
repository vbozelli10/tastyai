"""A stand-in for the LangFuse service, on this machine (add-tracing D17).

The LangFuse package is pointed at it with a base URL. It answers the check of the
keys (accept, refuse, or answer slowly), receives the spans the package sends and
decodes them, and can be closed. Nothing leaves the machine.
"""

from __future__ import annotations

import gzip
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

PROJECT = {"id": "project-1", "name": "test", "organization": {"id": "org-1", "name": "test"}, "metadata": {}}


@dataclass
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_id: str
    attributes: dict[str, Any]


def _value(v: Any) -> Any:
    kind = v.WhichOneof("value")
    if kind == "array_value":
        return [_value(x) for x in v.array_value.values]
    return getattr(v, kind) if kind else None


@dataclass
class TracingService:
    """`keys`: "accept", "refuse" or "slow" (answers after `delay_s`). `ingest_delay_s`: how long each batch of spans waits."""

    keys: str = "accept"
    delay_s: float = 0.0
    ingest_delay_s: float = 0.0
    checks: int = 0
    batches: int = 0
    spans: list[Span] = field(default_factory=list)
    scores: list[dict[str, Any]] = field(default_factory=list)  # the bodies of POST /api/public/scores
    refuse_scores: bool = False
    public_key: str = field(default_factory=lambda: f"pk-lf-test-{uuid.uuid4().hex[:12]}")  # one client per test
    secret_key: str = "sk-lf-test-not-real"

    def __post_init__(self) -> None:
        service = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # quiet
                pass

            def _answer(self, status: int, body: Any) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                if self.path.startswith("/api/public/projects"):
                    service.checks += 1
                    if service.keys == "slow":
                        time.sleep(service.delay_s)
                    if service.keys == "refuse":
                        return self._answer(401, {"message": "Invalid credentials"})
                    return self._answer(200, {"data": [PROJECT]})
                return self._answer(404, {"message": "not found"})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                if self.path.endswith("/otel/v1/traces"):
                    if service.ingest_delay_s:
                        time.sleep(service.ingest_delay_s)
                    if self.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
                    request = ExportTraceServiceRequest()
                    request.ParseFromString(body)
                    service.batches += 1
                    for resource in request.resource_spans:
                        for scope in resource.scope_spans:
                            for span in scope.spans:
                                service.spans.append(
                                    Span(
                                        name=span.name,
                                        trace_id=span.trace_id.hex(),
                                        span_id=span.span_id.hex(),
                                        parent_id=span.parent_span_id.hex(),
                                        attributes={a.key: _value(a.value) for a in span.attributes},
                                    )
                                )
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-protobuf")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return None
                if self.path.endswith("/api/public/scores"):
                    if service.refuse_scores:
                        return self._answer(500, {"message": "scores are refused"})
                    sent = json.loads(body or b"[]")
                    service.scores.extend(sent if isinstance(sent, list) else [sent])
                    return self._answer(200, {"id": "score"})
                return self._answer(200, {})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def names(self) -> list[str]:
        return [s.name for s in self.spans]

    def attribute(self, key: str) -> set[Any]:
        values = set()
        for span in self.spans:
            value = span.attributes.get(key)
            values.add(tuple(value) if isinstance(value, list) else value)
        return values


def closed_url() -> str:
    """An address on this machine where nothing listens."""
    service = TracingService()
    url = service.base_url
    service.close()
    return url
