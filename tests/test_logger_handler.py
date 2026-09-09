import logging
import json
from logging.handlers import TimedRotatingFileHandler
from uuid import uuid4

from utils.config_handler import logging_conf
from utils.logger_handler import get_logger


def test_default_logger_keeps_console_quiet_and_file_detailed(tmp_path):
    logger = get_logger(
        name=f"test_logger_{uuid4().hex}",
        log_file=tmp_path / "test.log",
    )
    console_handler = next(
        handler
        for handler in logger.handlers
        if isinstance(handler, logging.StreamHandler)
        and not isinstance(handler, logging.FileHandler)
    )
    file_handler = next(
        handler for handler in logger.handlers if isinstance(handler, logging.FileHandler)
    )

    assert console_handler.level == logging.WARNING
    assert file_handler.level == logging.DEBUG


def test_file_log_is_json_and_masks_sensitive_values(tmp_path):
    log_file = tmp_path / "agent.log"
    logger = get_logger(name=f"test_logger_{uuid4().hex}", log_file=log_file)

    logger.info("token=secret password=hello Authorization: Bearer abc.def.ghi")

    payload = json.loads(log_file.read_text(encoding="utf-8"))
    assert payload["level"] == "INFO"
    assert payload["logger"].startswith("test_logger_")
    assert "secret" not in payload["message"]
    assert "hello" not in payload["message"]
    assert "abc.def.ghi" not in payload["message"]


def test_file_handler_uses_configured_timed_rotation(tmp_path):
    logger = get_logger(
        name=f"test_logger_{uuid4().hex}",
        log_file=tmp_path / "agent.log",
    )

    file_handler = next(
        handler for handler in logger.handlers if isinstance(handler, TimedRotatingFileHandler)
    )

    assert file_handler.backupCount == logging_conf["backup_count"]
