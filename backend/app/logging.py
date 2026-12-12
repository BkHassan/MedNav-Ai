import json
import logging
import time
from datetime import datetime, timezone

from flask import Flask, g, request


class JsonFormatter(logging.Formatter):
    """One JSON object per line. Add fields with extra={"context": {...}}."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **getattr(record, "context", {}),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(app: Flask) -> None:
    # app.logger is named "app", so every app.* module logger inherits this.
    logger = logging.getLogger(app.name)
    logger.setLevel(app.config["LOG_LEVEL"])
    if not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)

    @app.before_request
    def start_timer():
        g.started_at = time.perf_counter()

    @app.after_request
    def log_request(response):
        # Path only: bodies and query strings may hold private data.
        context = {
            "method": request.method,
            "path": request.path,
            "status": response.status_code,
        }
        if "started_at" in g:
            context["duration_ms"] = round((time.perf_counter() - g.started_at) * 1000, 1)
        app.logger.info("request", extra={"context": context})
        return response
