# 生产级日志设计

## 目标

在不修改现有 `logger.debug/info/warning/error` 调用代码的前提下，让单机项目的日志更安全、更容易管理。

## 范围

统一日志层将提供 JSON 结构化文件日志、可控的磁盘占用和集中脱敏能力。终端继续保持简洁，原有日志等级配置仍然有效。

## 设计方案

### 结构化文件日志

文件日志每一行都是一个 JSON 对象，包含时间、日志等级、记录器名称、模块、文件行号、日志内容；若发生异常，还会记录异常栈。即使当前不接日志平台，之后也能按固定字段检索日志。

### 日志轮转与保留

将目前按日期命名的普通 `FileHandler` 替换为按天轮转的 `TimedRotatingFileHandler`。当前日志文件固定为 `logs/agent.log`，历史日志会自动附带日期后缀。`backup_count` 控制保留份数，超过数量的旧日志由处理器自动删除；默认保留 14 天。

### 集中脱敏

在日志处理器上增加脱敏过滤器：日志写入终端或文件前，统一遮盖密码、Token、Authorization、API Key、JWT、Cookie、图片 Base64 等敏感值。过滤器支持常见的 `key=value`、JSON 字段和 Bearer Token 写法，并且不会修改业务代码原始对象。

### 配置项

`config/logging.yml` 新增 `file_format`、`rotation_when`、`rotation_interval`、`backup_count`。这些配置可通过环境变量覆盖；原有的 `console_level`、`file_level`、`third_party_level` 保持不变。

## 不在本次范围内

- 不接入远程日志平台、日志采集器或告警系统。
- 不修改 API 返回、数据库数据或 Agent 业务逻辑。
- 除已处理的 Jieba 初始化提示外，不全局关闭 Python 警告。

## 验收标准

1. 现有日志调用代码无需修改，仍可正常运行。
2. 默认文件日志为每行一个合法 JSON，且包含日志元数据。
3. 格式化后的终端和文件日志中均不出现敏感原文。
4. 按天轮转处理器读取配置的保留份数并自动清理历史日志。
5. 终端默认仍为 `WARNING`，文件默认仍为 `DEBUG`。
