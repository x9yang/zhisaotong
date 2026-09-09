from observability.tracing import get_tracing_health, init_tracing, start_span


def test_start_span_works_when_disabled():
    init_tracing({"enabled": False})

    with start_span("unit.test") as span:
        span.set_attribute("request.id", "abc")
        span.record_exception(ValueError("boom"))

    assert get_tracing_health()["enabled"] is False


def test_start_span_fail_open_when_optional_dependency_missing():
    init_tracing({"enabled": True, "otlp_endpoint": ""})

    with start_span("unit.test") as span:
        span.set_attribute("component", "test")

    health = get_tracing_health()
    assert "available" in health


def test_tracing_stays_off_when_observability_is_enabled_but_tracing_is_disabled():
    init_tracing({"enabled": True, "tracing_enabled": False})

    assert get_tracing_health()["enabled"] is False
