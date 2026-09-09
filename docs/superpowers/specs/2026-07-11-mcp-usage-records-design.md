# MCP 使用记录查询设计

## 目标

将报告 Agent 的使用记录来源从本地进程内直接读取 CSV，改为通过独立 MCP 服务查询。当前仍以 `data/external/records.csv` 模拟云端数据库，后续可只替换 MCP 服务的数据访问层，而不改变 Agent 调用方式。

## 架构

新增一个可独立启动的 Python MCP Server，使用 stdio 作为传输层，并只暴露一个工具：

`query_usage_records(user_id: str, start_date: str, end_date: str)`

MCP Server 负责读取 CSV、校验参数、按用户 ID 和闭区间日期过滤记录，并返回 JSON 数组。Agent 侧通过 MCP Client 启动该 Server 子进程并调用工具；报告生成链路不再读取 CSV。

## 数据与工具契约

CSV 的 `time` 列为 `YYYY-MM`。查询参数 `start_date` 和 `end_date` 同样使用 `YYYY-MM`，且查询范围包含边界。

工具成功时返回 JSON 字符串数组；每一项包含：`user_id`、`time`、`feature`、`efficiency`、`consumables`、`comparison`。没有匹配记录时返回空数组 `[]`。

日期格式不合法或开始日期晚于结束日期时，MCP Server 返回清晰的工具错误。CSV 缺失或格式错误时，服务记录错误并向调用方暴露可理解的失败信息，不返回伪造数据。

## Agent 集成

现有 `fetch_external_data(user_id, month)` 将替换为面向时间范围的 Agent 工具。该工具调用 MCP Client，而不导入或读取 CSV 文件。报告提示词改为：先取得当前用户 ID；根据用户明确提出的起止时间查询；用户未指定时间时，使用当前月的开始和结束值；随后基于 MCP 返回记录生成报告。

本项目现有的 `get_user_id` 仍是演示用身份来源，未在本次范围内改变鉴权模型。

## 运行方式

MCP Server 可通过 Python 模块命令独立启动并通过 stdio 与任意兼容 MCP Client 通信。Agent 运行时由客户端适配层负责创建其子进程和会话。README 会列出依赖、启动命令以及工具参数示例。

## 测试

测试覆盖：日期范围（含边界）过滤、指定用户隔离、空结果、日期参数校验，以及 Agent 工具通过 MCP Client 获得结果。测试使用临时 CSV 与可注入客户端/传输配置，避免依赖真实云端或外部网络。

## 非目标

- 不在本次实现真实云数据库、网络部署、鉴权或多租户授权。
- 不修改 CSV 的既有业务数据。
- 不改变报告的内容生成逻辑，只改变记录获取路径与时间范围能力。
