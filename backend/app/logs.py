"""One JSON object per line. Paths are logged without query strings, because a search
can hold a patient reference."""

import json
import logging
import sys
import time
import uuid

from fastapi import Request

EXTRA = ("request_id", "method", "path", "status", "ms", "user_id", "error")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname.lower(),
            "message": record.getMessage(),
        }
        line |= {key: getattr(record, key) for key in EXTRA if hasattr(record, key)}
        if record.exc_info:
            # The type and place, not the message: database errors can quote patient data.
            kind, _, trace = record.exc_info
            while trace and trace.tb_next:
                trace = trace.tb_next
            line["error"] = kind.__name__ if kind else None
            if trace:
                line["where"] = f"{trace.tb_frame.f_code.co_filename}:{trace.tb_lineno}"
        return json.dumps(line)


def set_up_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger("app")
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    root.propagate = False
    logging.getLogger("uvicorn.access").disabled = True


async def log_requests(request: Request, call_next):
    log = logging.getLogger("app.requests")
    request_id, started = uuid.uuid4().hex[:12], time.perf_counter()
    details = {"request_id": request_id, "method": request.method, "path": request.url.path}
    try:
        response = await call_next(request)
    except Exception:
        log.exception("request failed", extra=details)
        raise
    details |= {
        "status": response.status_code,
        "ms": round((time.perf_counter() - started) * 1000),
        "user_id": getattr(request.state, "user_id", None),
    }
    log.info("request", extra=details)
    response.headers["X-Request-ID"] = request_id
    return response
