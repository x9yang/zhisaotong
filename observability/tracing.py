"""OpenTelemetry tracing helpers with a no-op fallback."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

_health = {
    "enabled": False,
    "available": False,
    "error": "",
}
_tracer = None


class NoopSpan:
    def set_attribute(self, _key: str, _value: Any) -> None:
        return None

    def record_exception(self, _exception: Exception) -> None:
        return None

    def set_status(self, _status: Any) -> None:
        return None


def init_tracing(config: dict | None = None) -> None:
    """Initialize tracing if OpenTelemetry is installed and enabled."""
    global _tracer, _health
    config = config or {}
    # 总观测开关仅控制指标/事件；链路追踪必须显式开启，避免将 Span JSON 打到控制台。
    enabled = bool(config.get("tracing_enabled"))
    _health = {"enabled": enabled, "available": False, "error": ""}
    _tracer = None
    if not enabled:
        return

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

        service_name = config.get("service_name", "multimind-agent")
        provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer(service_name)
        _health["available"] = True
    except Exception as exc:
        _health["available"] = False
        _health["error"] = str(exc)


def get_tracing_health() -> dict:
    return dict(_health)


@contextmanager
def start_span(name: str, attributes: dict | None = None):
    if not _tracer:
        span = NoopSpan()
        for key, value in (attributes or {}).items():
            span.set_attribute(key, value)
        yield span
        return

    try:
        with _tracer.start_as_current_span(name) as span:
            for key, value in (attributes or {}).items():
                span.set_attribute(key, value)
            yield span
    except Exception:
        yield NoopSpan()
