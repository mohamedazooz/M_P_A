from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from fastapi import FastAPI, Request

if TYPE_CHECKING:
    from opentelemetry.sdk.trace import TracerProvider

logger = logging.getLogger(__name__)
_ALLOWED_LANGSMITH_HOSTS = {
    "api.smith.langchain.com",
    "eu.api.smith.langchain.com",
    "apac.api.smith.langchain.com",
    "aws.api.smith.langchain.com",
}


def configure_observability(app: FastAPI, service_name: str) -> TracerProvider | None:
    """Enable sampled, privacy-minimal OTLP traces only after explicit opt-in.

    Does not auto-instrument HTTPX or record request/response bodies, headers,
    query strings, prompts, source code, or exception messages.
    """
    enabled = os.getenv("MPA_TRACING_ENABLED", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    api_key = os.getenv("LANGSMITH_API_KEY", "").strip()
    if not enabled or not api_key:
        return None

    endpoint = os.getenv(
        "LANGSMITH_ENDPOINT", "https://api.smith.langchain.com"
    ).strip().rstrip("/")
    try:
        parsed = urlsplit(endpoint)
    except ValueError:
        logger.warning("LangSmith tracing disabled: LANGSMITH_ENDPOINT is malformed.")
        return None
    if (
        parsed.scheme != "https"
        or parsed.hostname not in _ALLOWED_LANGSMITH_HOSTS
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        logger.warning(
            "LangSmith tracing disabled: endpoint is not an approved HTTPS origin."
        )
        return None

    try:
        sample_rate = float(os.getenv("MPA_TRACING_SAMPLE_RATE", "0.05"))
    except ValueError:
        sample_rate = 0.05
    sample_rate = max(0.0, min(1.0, sample_rate))
    project = os.getenv("LANGSMITH_PROJECT", "mpa").strip() or "mpa"

    try:
        from opentelemetry import trace
        from opentelemetry.context import attach, detach
        from opentelemetry.propagate import extract
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider as _TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import TraceIdRatioBased
    except ImportError as exc:
        logger.warning(
            "LangSmith tracing disabled: OpenTelemetry packages are unavailable (%s).",
            type(exc).__name__,
        )
        return None

    provider = None
    try:
        provider = _TracerProvider(
            resource=Resource.create({"service.name": service_name}),
            sampler=TraceIdRatioBased(sample_rate),
        )
        exporter = OTLPSpanExporter(
            endpoint=endpoint + "/otel/v1/traces",
            headers={"x-api-key": api_key, "Langsmith-Project": project},
            timeout=2,
        )
        provider.add_span_processor(
            BatchSpanProcessor(
                exporter,
                max_queue_size=256,
                max_export_batch_size=32,
                schedule_delay_millis=5000,
                export_timeout_millis=2000,
            )
        )
        trace.set_tracer_provider(provider)
        tracer = trace.get_tracer(service_name)

        @app.middleware("http")
        async def privacy_minimal_trace(request: Request, call_next):
            parent_context = extract(dict(request.headers))
            context_token = attach(parent_context)
            try:
                with tracer.start_as_current_span("http.server") as span:
                    span.set_attribute("http.request.method", request.method)
                    try:
                        response = await call_next(request)
                    except Exception as exc:
                        # Never record exception text, URLs, headers, or request data.
                        span.set_attribute("error.type", type(exc).__name__)
                        raise

                    route = request.scope.get("route")
                    route_template = getattr(route, "path", None)
                    if isinstance(route_template, str):
                        span.set_attribute("http.route", route_template)
                    span.set_attribute(
                        "http.response.status_code", response.status_code
                    )
                    if response.status_code >= 500:
                        span.set_attribute("error", True)
                    return response
            finally:
                detach(context_token)

        return provider
    except Exception as exc:
        if provider is not None:
            try:
                provider.shutdown()
            except Exception:
                pass
        logger.warning(
            "Optional LangSmith tracing could not be enabled (%s).",
            type(exc).__name__,
        )
        return None


def shutdown_observability(provider: TracerProvider | None) -> None:
    if provider is None:
        return
    try:
        provider.force_flush(timeout_millis=1000)
    except Exception:
        logger.warning("Optional tracing flush failed.")
    try:
        provider.shutdown()
    except Exception:
        logger.warning("Optional tracing shutdown failed.")
