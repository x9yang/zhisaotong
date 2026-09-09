"""Application logging with quiet console output and safe JSON file records."""
import json
import logging
import os
import re
from datetime import datetime, timezone
from logging.handlers import TimedRotatingFileHandler

from utils.config_handler import logging_conf
from utils.path_tool import get_abs_path


LOG_ROOT = get_abs_path("logs")
os.makedirs(LOG_ROOT, exist_ok=True)

DEFAULT_LOG_FORMAT = logging.Formatter(
    "%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s"
)

_THIRD_PARTY_LOGGERS = (
    "uvicorn.access",
    "uvicorn.error",
    "httpx",
    "httpcore",
    "langchain",
    "langchain_core",
    "chromadb",
)
_SENSITIVE_VALUE = r"(?:password|token|authorization|api[_-]?key|jwt|cookie|image[_-]?base64)"
_KEY_VALUE_PATTERN = re.compile(
    rf"(?i)([\"']?{_SENSITIVE_VALUE}[\"']?\s*[:=]\s*)([\"'][^\"']*[\"']|[^,\s}}\]]+)"
)
_BEARER_PATTERN = re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+\-/=]+")


def _log_level(value, fallback: int) -> int:
    if isinstance(value, int):
        return value
    return getattr(logging, str(value or "").upper(), fallback)


def redact_sensitive_text(value: object) -> str:
    """Return a safe display value without mutating the caller's object."""
    text = str(value)
    text = _BEARER_PATTERN.sub(r"\1***", text)
    return _KEY_VALUE_PATTERN.sub(r"\1***", text)


class SensitiveDataFilter(logging.Filter):
    """Mask sensitive values after interpolation and before handler output."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact_sensitive_text(record.getMessage())
            record.args = ()
        except Exception:
            record.msg = "[日志内容格式化失败，已隐藏]"
            record.args = ()
        return True


class JsonLogFormatter(logging.Formatter):
    """Emit one searchable JSON object per file-log line."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "module": record.module,
            "line": record.lineno,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_third_party_loggers() -> None:
    level = _log_level(logging_conf.get("third_party_level"), logging.WARNING)
    for name in _THIRD_PARTY_LOGGERS:
        logging.getLogger(name).setLevel(level)


def get_logger(
    name: str = "agent",
    console_level: int | str | None = None,
    file_level: int | str | None = None,
    log_file=None,
) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    if logger.handlers:
        return logger

    redaction_filter = SensitiveDataFilter()
    console_handler = logging.StreamHandler()
    console_handler.setLevel(_log_level(console_level or logging_conf.get("console_level"), logging.WARNING))
    console_handler.setFormatter(DEFAULT_LOG_FORMAT)
    console_handler.addFilter(redaction_filter)
    logger.addHandler(console_handler)

    target_path = log_file or os.path.join(LOG_ROOT, f"{name}.log")
    file_handler = TimedRotatingFileHandler(
        target_path,
        when=str(logging_conf.get("rotation_when", "midnight")),
        interval=int(logging_conf.get("rotation_interval", 1)),
        backupCount=int(logging_conf.get("backup_count", 14)),
        encoding="utf-8",
        utc=False,
    )
    file_handler.setLevel(_log_level(file_level or logging_conf.get("file_level"), logging.DEBUG))
    file_handler.setFormatter(
        JsonLogFormatter()
        if str(logging_conf.get("file_format", "json")).lower() == "json"
        else DEFAULT_LOG_FORMAT
    )
    file_handler.addFilter(redaction_filter)
    logger.addHandler(file_handler)
    return logger


configure_third_party_loggers()
logger = get_logger()
