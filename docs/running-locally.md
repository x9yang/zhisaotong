# 本地运行指南

返回 [README](../README.md)。以下命令从仓库根目录执行。需要 Python 3.10+，推荐 Node.js 20 与 npm；完整问答需要聊天模型和 DashScope Embedding 服务。Redis 可选。

## 安装依赖

```bash
python -m venv .venv
```

PowerShell 激活：

```powershell
.\.venv\Scripts\Activate.ps1
```

Bash 激活：

```bash
source .venv/bin/activate
```

然后安装依赖：

```bash
python -m pip install -r requirements.txt
npm --prefix web install
```

若 PowerShell 阻止激活，可用 .\.venv\Scripts\python.exe 替代后续 python，无须修改系统执行策略。

## 环境配置

复制 [.env.example](../.env.example) 为 .env，作为本机配置模板。**项目不会自动读取 .env**：请在启动后端的终端设置环境变量，或让 IDE 注入。不要将模板当作可直接执行的 Shell 脚本。

| 变量 | 用途 |
| --- | --- |
| CHAT_MODEL_NAME、CHAT_API_BASE、CHAT_API_KEY | 与供应商匹配的 OpenAI 兼容聊天模型配置 |
| EMBEDDING_MODEL_NAME、EMBEDDING_API_KEY | DashScope 向量模型与密钥，默认模型见 config/rag.yml |
| JWT_SECRET | 本机随机生成的足够长的签名密钥 |
| GITHUB_CLIENT_ID、GITHUB_CLIENT_SECRET、GITHUB_REDIRECT_URI | 可选 OAuth；本地回调可设为 http://localhost:8000/api/auth/github/callback |
| GAODE_KEY | 可选天气查询 |
| REDIS_HOST、REDIS_PORT、REDIS_DB、REDIS_PASSWORD | 可选缓存与限流服务 |
| LOCAL_BASE_MODEL、LOCAL_LORA_MODEL、LOCAL_DEVICE | 仅在 config/rag.yml 设置 `model_type: local` 时使用；另需准备模型和对应依赖，非默认启动路径 |

PowerShell 示例，替换示例文字为自己的配置：

```powershell
$env:CHAT_API_KEY = '替换为聊天模型密钥'
$env:EMBEDDING_API_KEY = '替换为DashScope密钥'
$env:JWT_SECRET = '替换为本机随机生成的长密钥'
```

Bash 对应写法：

```bash
export CHAT_API_KEY='替换为聊天模型密钥'
export EMBEDDING_API_KEY='替换为DashScope密钥'
export JWT_SECRET='替换为本机随机生成的长密钥'
```

切换聊天服务时也设置 CHAT_MODEL_NAME 和 CHAT_API_BASE。非空环境变量覆盖 YAML，见 [配置加载器](../utils/config_handler.py)。向量路径见 [Chroma 配置](../config/chroma.yml)，日志和观测配置位于 config/。配置在启动时读取，修改后重启后端。聊天模型密钥不能代替 DashScope 密钥。

## 入库与重建

首次运行准备向量库：

```bash
python -m rag.vector_store
```

命令读取 data/ 中配置允许的资料，调用 Embedding 并持久化到 chroma_db/，末尾执行示例检索。新增或修改 TXT/PDF 后再次运行可增量更新。

完整重建前先停止后端，备份并移走配置中的向量目录和 md5.text，再执行入库。必须同时处理哈希记录，否则文档可能被当作未变更而跳过。向量目录还可能包含语义缓存，先确认需要保留的数据；不要删除整个 data/。

## 开发模式

在已设置环境变量的终端运行：

```bash
python -m uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
```

另开终端启动 Vue：

```bash
npm --prefix web run dev
```

访问 [前端](http://localhost:5173)，注册并登录；后端有 [API 文档](http://localhost:8000/docs) 和 [健康接口](http://localhost:8000/api/health)。健康检查成功不代表模型、Embedding 或 MCP 已通过端到端验证。

## 生产模式启动命令

```bash
npm --prefix web run build
python -m uvicorn api.main:app --host 0.0.0.0 --port 8000
```

构建成功后，FastAPI 启动时发现 web/dist 并托管页面，可访问 [后端托管前端](http://localhost:8000)。这是仓库支持的启动方式，不是已完成部署的声明；本地状态与并发限制见 [架构说明](architecture.md)。

**GitHub OAuth 的当前限制：**[回调处理代码](../api/auth.py) 在成功或失败后均重定向到 `http://localhost:5173/login`，其中成功时附带登录参数。GITHUB_REDIRECT_URI 只配置 GitHub 返回后端的回调地址，单独设置它不能使仅开放 8000 端口的托管模式完成 OAuth。使用 OAuth 时需运行 5173 开发前端，或修改代码中的前端重定向地址；仅运行 8000 时可使用本地账号登录。

## Redis 与 MCP

Redis 默认连接见 [redis.yml](../config/redis.yml)。未运行 Redis 时可继续尝试主流程，缓存、Embedding 缓存和限流会降级；应用包含本地 Redis 进程管理逻辑，但不应假设每台电脑都有可启动的 Redis 程序。

[MCP 服务](../mcp_server/usage_records_server.py) 由客户端按需启动，继承后端环境，无须手动常驻运行。单独调试可执行：

```bash
python -m mcp_server.usage_records_server
```

它通过 stdio 等待 MCP 协议消息，不会显示网页。工具 query_usage_records 接收 user_id、start_date、end_date，月份为 YYYY-MM，包含两端月份。数据来自 [模拟 CSV](../data/external/records.csv)；没有对应用户和月份的数据时，不能期待产生真实使用报告。

## 验证

```bash
python -m pytest -q
npm --prefix web run test:unit
npm --prefix web run build
python -m eval.harness
```

默认评测验证 fake 组件下的案例。真实模式调用外部服务并可能产生费用：

```bash
python -m eval.harness --mode real --output data/eval/latest_real_report.json
```

检查报告中的 execution_errors，详见 [评测说明](evaluation-report.md)。

## 常见问题

| 现象 | 排查方式 |
| --- | --- |
| 缺少密钥或认证失败 | 变量必须在启动后端的终端中生效；仅编辑 .env 无效。核对模型名、地址、额度与供应商 |
| Redis 连接失败 | 检查服务和连接配置；允许降级时也不能假定限流仍有效 |
| 没有知识库结果 | 确认 Embedding 可用并完成入库；重建时同时处理向量库与哈希记录 |
| 后端响应但页面打不开 | 开发访问 5173；托管模式先构建 web/dist 再重启后端 |
| vite 不存在或构建失败 | 执行 npm --prefix web install，检查 Node 版本并阅读实际错误 |
| MCP 启动失败 | 确认当前虚拟环境已安装 requirements，模块可启动、CSV 存在；检查服务日志 |
| 图片分析失败 | 检查 DashScope 密钥与模型权限；当前共享临时文件不适合并发上传 |
| OAuth 回调失败 | 登记地址须与 GITHUB_REDIRECT_URI 一致；当前代码还固定跳转到 5173/login，需运行开发前端或修改该重定向。也可用本地账号登录 |

账号、记忆、日志与向量数据属于本机运行状态，不应作为源码提交。
