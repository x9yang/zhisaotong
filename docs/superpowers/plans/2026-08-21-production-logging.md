# 生产级日志实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为现有项目提供 JSON 文件日志、自动轮转清理和集中敏感信息脱敏。

**Architecture:** 所有业务模块继续调用现有 `logger`。统一日志处理器在写入终端或文件前完成脱敏；文件端使用按天轮转处理器和 JSON 格式化器。日志参数由 `config/logging.yml` 与环境变量控制。

**Tech Stack:** Python 标准库 logging、TimedRotatingFileHandler、pytest、YAML。

---

### Task 1: 先为结构化日志、脱敏和轮转写失败测试

**Files:** Modify `tests/test_logger_handler.py`.

- [x] **Step 1: 添加以下测试：**

```python
def test_file_log_is_json_and_masks_sensitive_values(tmp_path):
    logger = get_logger(name=unique_name, log_file=tmp_path / "agent.log")
    logger.info("token=secret password=hello Authorization: Bearer abc.def.ghi")
    payload = json.loads((tmp_path / "agent.log").read_text(encoding="utf-8"))
    assert payload["level"] == "INFO"
    assert "secret" not in payload["message"]
    assert "abc.def.ghi" not in payload["message"]

def test_file_handler_uses_configured_timed_rotation(tmp_path):
    logger = get_logger(name=unique_name, log_file=tmp_path / "agent.log")
    handler = next(handler for handler in logger.handlers if isinstance(handler, TimedRotatingFileHandler))
    assert handler.backupCount == logging_conf["backup_count"]
```

- [x] **Step 2: 运行 `python -m pytest tests/test_logger_handler.py -q`，确认测试因当前文件不是 JSON、未使用轮转处理器而失败。**

### Task 2: 实现统一 JSON 格式、脱敏和日志轮转

**Files:** Modify `utils/logger_handler.py`, `utils/config_handler.py`, `config/logging.yml`.

- [x] **Step 1: 新增 `JsonLogFormatter`，输出 `timestamp`、`level`、`logger`、`module`、`line`、`message` 和可选 `exception`。**
- [x] **Step 2: 新增 `SensitiveDataFilter`，遮盖 `password`、`token`、`authorization`、`api_key`、`jwt`、`cookie`、`image_base64` 与 Bearer Token。**
- [x] **Step 3: 使用 `TimedRotatingFileHandler` 替代 `FileHandler`，默认每天轮转、保留 14 份历史日志；终端仍使用文本格式。**
- [x] **Step 4: 给 `load_logging_config` 增加配置与环境变量覆盖：`LOG_FILE_FORMAT`、`LOG_ROTATION_WHEN`、`LOG_ROTATION_INTERVAL`、`LOG_BACKUP_COUNT`。**
- [x] **Step 5: 运行 `python -m pytest tests/test_logger_handler.py -q`，确认通过。**

### Task 3: 全量验证与提交

**Files:** Modify `docs/superpowers/plans/2026-08-21-production-logging.md`.

- [x] **Step 1: 运行 `python -m pytest -q --basetemp .pytest_tmp/production-logging-final`，确认全量测试通过。**
- [x] **Step 2: 运行 `git diff --check` 与 `git status --short`，确认无空白错误、未提交生成日志。**
- [x] **Step 3: 提交实现与完成计划。**
