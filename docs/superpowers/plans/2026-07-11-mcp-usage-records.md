# MCP 使用记录服务实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 通过独立 stdio MCP 服务查询 CSV 模拟的云端使用记录，并接入 Report Agent。

**Architecture:** `mcp_server/usage_records_server.py` 负责 CSV 查询并暴露 `query_usage_records`。`agent/tools/usage_records_mcp.py` 通过 MCP stdio 客户端启动并调用服务；LangChain 报告工具只依赖该适配层。

**Tech Stack:** Python、MCP Python SDK、LangChain、pytest。

---

## 文件结构

- 新建 `mcp_server/__init__.py`：使服务可由 Python 模块启动。
- 新建 `mcp_server/usage_records_server.py`：CSV 查询函数和 FastMCP stdio 服务。
- 新建 `agent/tools/usage_records_mcp.py`：Agent 侧 MCP 客户端适配器。
- 修改 `agent/tools/agent_tools.py`：移除 CSV 直接读取，注册 MCP 查询工具。
- 修改 `agent/report_agent.py`、`prompts/report_prompt.txt`、`requirements.txt`、`README.md`。
- 新建 `tests/test_usage_records_server.py`、`tests/test_usage_records_mcp_client.py`。

### Task 1: 先以测试定义 CSV 日期范围查询

**Files:**
- Create: `mcp_server/__init__.py`
- Create: `mcp_server/usage_records_server.py`
- Test: `tests/test_usage_records_server.py`

- [ ] **Step 1: 写入失败测试**

```python
def test_query_records_filters_by_user_and_inclusive_month_range(tmp_path):
    source = tmp_path / "records.csv"
    source.write_text(
        "user_id,feature,efficiency,consumables,comparison,time\n"
        "1001,A,90%,good,up,2025-01\n"
        "1001,B,91%,good,flat,2025-02\n"
        "1002,C,92%,good,up,2025-02\n"
        "1001,D,93%,low,down,2025-03\n", encoding="utf-8")
    assert query_records("1001", "2025-02", "2025-03", source) == [
        {"user_id": "1001", "feature": "B", "efficiency": "91%", "consumables": "good", "comparison": "flat", "time": "2025-02"},
        {"user_id": "1001", "feature": "D", "efficiency": "93%", "consumables": "low", "comparison": "down", "time": "2025-03"},
    ]
```

- [ ] **Step 2: 验证测试失败**

Run: `pytest tests/test_usage_records_server.py::test_query_records_filters_by_user_and_inclusive_month_range -q`

Expected: 因 `mcp_server.usage_records_server` 不存在而失败。

- [ ] **Step 3: 最小实现**

实现 `query_records(user_id, start_date, end_date, csv_path)`：以 `datetime.strptime(value, "%Y-%m")` 校验两个日期，开始时间晚于结束时间时抛出 `ValueError("开始日期不能晚于结束日期")`；用 `csv.DictReader` 读取并返回用户 ID 相同、月份位于闭区间的字典列表，字段固定为 `user_id`、`feature`、`efficiency`、`consumables`、`comparison`、`time`。

- [ ] **Step 4: 验证通过并补充无记录/非法日期测试**

Run: `pytest tests/test_usage_records_server.py -q`

Expected: 查询边界、用户隔离、空列表及非法日期均通过。

### Task 2: 暴露可独立运行的 stdio MCP 服务

**Files:**
- Modify: `mcp_server/usage_records_server.py`
- Modify: `requirements.txt`
- Test: `tests/test_usage_records_server.py`

- [ ] **Step 1: 写入 MCP 工具失败测试**

```python
def test_query_usage_records_returns_json_array(monkeypatch, tmp_path):
    source = tmp_path / "records.csv"
    source.write_text("user_id,feature,efficiency,consumables,comparison,time\n1001,A,90%,good,up,2025-01\n", encoding="utf-8")
    monkeypatch.setattr(usage_records_server, "DEFAULT_CSV_PATH", source)
    assert json.loads(usage_records_server.query_usage_records("1001", "2025-01", "2025-01"))[0]["feature"] == "A"
```

- [ ] **Step 2: 验证失败**

Run: `pytest tests/test_usage_records_server.py::test_query_usage_records_returns_json_array -q`

Expected: 因 `query_usage_records` 未定义而失败。

- [ ] **Step 3: 加入 MCP 服务**

在 `requirements.txt` 增加 `mcp`。服务定义 `DEFAULT_CSV_PATH = Path(__file__).resolve().parents[1] / "data" / "external" / "records.csv"`、`mcp = FastMCP("usage-records")`，并用 `@mcp.tool()` 注册 `query_usage_records(user_id, start_date, end_date) -> str`。该工具以 `json.dumps(query_records(...), ensure_ascii=False)` 返回结果；`if __name__ == "__main__": mcp.run(transport="stdio")`。

- [ ] **Step 4: 验证通过**

Run: `pytest tests/test_usage_records_server.py -q`

Expected: PASS。

### Task 3: 以 MCP 客户端替换 Agent 的本地 CSV 访问

**Files:**
- Create: `agent/tools/usage_records_mcp.py`
- Modify: `agent/tools/agent_tools.py`
- Modify: `agent/report_agent.py`
- Test: `tests/test_usage_records_mcp_client.py`

- [ ] **Step 1: 写入适配器失败测试**

```python
def test_client_forwards_range_to_mcp_tool():
    seen = {}
    client = UsageRecordsMcpClient(call_tool=lambda name, args: seen.update(name=name, args=args) or "[]")
    assert client.query("1001", "2025-01", "2025-02") == "[]"
    assert seen == {"name": "query_usage_records", "args": {"user_id": "1001", "start_date": "2025-01", "end_date": "2025-02"}}
```

- [ ] **Step 2: 验证失败**

Run: `pytest tests/test_usage_records_mcp_client.py::test_client_forwards_range_to_mcp_tool -q`

Expected: 因 `UsageRecordsMcpClient` 不存在而失败。

- [ ] **Step 3: 实现 MCP 客户端适配器**

`UsageRecordsMcpClient.query` 调用注入的 `call_tool`，或调用内部 `_call_stdio_tool`。后者使用 `sys.executable -m mcp_server.usage_records_server`、MCP SDK 的 `stdio_client`、`ClientSession`、`initialize` 和 `call_tool`，并返回首个文本内容。适配器不得导入或读取 CSV。

- [ ] **Step 4: 写入 LangChain 工具失败测试并验证**

测试 `query_usage_records.invoke({"user_id":"1001","start_date":"2025-01","end_date":"2025-02"})` 通过 monkeypatch 的 `UsageRecordsMcpClient` 得到结果并捕获同样的三个参数。运行：`pytest tests/test_usage_records_mcp_client.py -q`。Expected: 先因工具不存在失败。

- [ ] **Step 5: 注册最小 LangChain 工具并更新 Agent**

从 `agent_tools.py` 移除 `external_data`、`generate_external_data`、`get_abs_path` 相关 CSV 访问。新增 `@tool` 的 `query_usage_records(user_id, start_date, end_date)`，调用 `UsageRecordsMcpClient().query(...)`；异常时记录日志并返回“使用记录查询失败，请稍后重试”。`report_agent.py` 用该工具替换 `fetch_external_data` 的导入和注册。

- [ ] **Step 6: 验证通过**

Run: `pytest tests/test_usage_records_mcp_client.py -q`

Expected: PASS。

### Task 4: 提示词、文档及完整验证

**Files:**
- Modify: `prompts/report_prompt.txt`
- Modify: `README.md`
- Test: `tests/test_usage_records_mcp_client.py`

- [ ] **Step 1: 写入提示词契约失败测试**

```python
def test_report_prompt_describes_mcp_date_range_tool():
    prompt = Path("prompts/report_prompt.txt").read_text(encoding="utf-8")
    assert "query_usage_records" in prompt
    assert "start_date" in prompt
    assert "end_date" in prompt
```

- [ ] **Step 2: 验证失败**

Run: `pytest tests/test_usage_records_mcp_client.py::test_report_prompt_describes_mcp_date_range_tool -q`

Expected: 旧提示词仍提及 `fetch_external_data`，因此失败。

- [ ] **Step 3: 修改提示词和 README**

提示词说明 `query_usage_records` 通过 MCP 按用户与闭区间月份查询；用户未提供时间段时，当前月同时作为起止月份。README 新增运行命令 `python -m mcp_server.usage_records_server` 及三个参数的工具契约。

- [ ] **Step 4: 完整验证**

Run: `pytest tests/test_usage_records_server.py tests/test_usage_records_mcp_client.py tests/test_eval_real_runner.py -q`

Expected: 全部 PASS，且无新警告。

- [ ] **Step 5: 仅提交本功能文件**

Run: `git add mcp_server agent/tools/usage_records_mcp.py agent/tools/agent_tools.py agent/report_agent.py prompts/report_prompt.txt requirements.txt README.md tests/test_usage_records_server.py tests/test_usage_records_mcp_client.py docs/superpowers/plans/2026-07-11-mcp-usage-records.md && git commit -m "feat: query usage records through MCP"`

## 自检

- 规范要求的 stdio 服务、用户和时间范围、JSON 返回、Agent MCP 调用、错误处理、文档与测试均对应到具体任务。
- 全链路统一使用 `user_id`、`start_date`、`end_date` 与 `YYYY-MM`。
- 没有未定义的延后工作或模糊的错误处理要求。
