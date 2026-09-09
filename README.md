# 智扫通 · MultiMindAgent

面向扫地机器人售后与使用咨询的多 Agent 客服项目，将产品知识问答、图片诊断和使用报告接入同一条流式对话链路。

An agent-based customer support application for robot vacuums, combining retrieval-augmented answers, image analysis, and usage reports.

## 解决什么问题

扫地机器人咨询既涉及说明书和维护知识，也涉及图片中的异常、用户自己的使用记录。Supervisor 将请求分流到不同 Agent，让知识检索、图像分析和记录查询承担明确职责，再用认证、会话记忆和缓存策略连接成应用。使用记录来自 CSV 模拟数据，模型回答依赖外部服务；本仓库不提供线上部署或生产性能承诺。

## 3分钟阅读路径

1. **第 1 分钟：**看下面的能力与架构图，了解请求经过哪些组件。
2. **第 2 分钟：**读 [架构说明](docs/architecture.md)，重点看缓存隔离与故障边界；入口代码是 [聊天服务](api/services/chat_service.py) 和 [Supervisor](agent/supervisor.py)。
3. **第 3 分钟：**按 [本地运行指南](docs/running-locally.md) 启动，或看 [评测说明](docs/evaluation-report.md) 与 [测试目录](tests)，了解如何验证实现。

## 已实现能力

- 产品问答：检索本地 TXT/PDF 知识资料，辅助选购、维护与故障排查。
- 意图分流：Supervisor 分配 QA、Report、Image Agent；有图片时直接进入图片路径。
- 图片诊断：上传图片后调用 DashScope 多模态接口，返回异常分析和维护建议。
- 使用报告：Report Agent 经 stdio MCP 查询指定用户、起止月份的模拟使用记录。
- 流式交互：Vue 携带 JWT 请求 FastAPI，SSE 逐步传回内容和结束/错误事件。
- 账号与记忆：本地注册登录、GitHub OAuth、管理员接口，以及会话上下文和按用户保存的长期记忆。
- 缓存治理：可选 Redis 精确缓存、Embedding 缓存与限流；稳定知识问答可走独立 Chroma 语义缓存。

## 架构概览

```mermaid
flowchart TD
    UI[Vue 3 / Vite] -->|JWT 请求| API[FastAPI / ChatService]
    API -->|SSE 响应| UI
    API --> AUTH[JWT / Auth]
    AUTH --> DB[(SQLite 用户库)]
    API --> SUP[Supervisor]
    SUP --> QA[QA Agent]
    SUP --> REPORT[Report Agent]
    SUP --> IMG[Image Agent]
    QA --> RAG[RAG 检索与总结]
    REPORT --> RAG
    IMG --> RAG
    RAG --> CHROMA[(Chroma 知识库)]
    API --> SC[语义缓存策略 / Chroma]
    API -.-> REDIS[(Redis 可选缓存与限流)]
    REPORT --> MCP[stdio MCP 使用记录服务]
    MCP --> CSV[CSV 模拟记录]
    QA --> LLM[OpenAI 兼容模型服务]
    REPORT --> LLM
    IMG --> LLM
    SUP --> LLM
    RAG --> LLM
    RAG --> DS[DashScope Embedding / 多模态]
    IMG --> DS
```

## 技术栈

| 层次 | 实际使用 |
| --- | --- |
| 前端 | Vue 3、Vite、Pinia、Vue Router、Axios |
| API | Python、FastAPI、Uvicorn、SSE |
| Agent | LangChain create_agent、LangGraph checkpointer、Supervisor |
| 模型 | OpenAI 兼容聊天接口；DashScope Embedding 与图片分析 |
| RAG | 文档加载与切分、Chroma 本地持久化 |
| 状态 | SQLite 用户库、本地记忆文件、可选 Redis |
| 认证 | JWT、密码哈希、GitHub OAuth |
| 工具协议 | MCP Python SDK、stdio 子进程 |
| 验证与观测 | pytest、Node 内置测试、Evaluation Harness、Prometheus、OpenTelemetry |

## 快速开始

使用 Python 3.10+，推荐 Node.js 20。以下命令在仓库根目录执行；先创建并激活 Python 虚拟环境。

```bash
python -m pip install -r requirements.txt
npm --prefix web install
```

复制 [.env.example](.env.example) 为本地 `.env` 备忘模板，填写聊天模型、DashScope Embedding 和 JWT 密钥。**程序读取进程环境变量，不会自动加载 .env**；请通过终端或 IDE 环境配置注入。具体 PowerShell / Bash 示例见 [配置与启动](docs/running-locally.md)。模型名称和接口地址应与所用服务匹配。

```bash
python -m rag.vector_store
python -m uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
```

另开终端启动前端：

```bash
npm --prefix web run dev
```

访问 [本地前端](http://localhost:5173)，API 文档位于 [Swagger UI](http://localhost:8000/docs)。Redis 可选；MCP 使用记录服务由客户端按需启动。

## 测试与评测

```bash
python -m pytest -q
npm --prefix web run test:unit
npm --prefix web run build
python -m eval.harness
```

默认 Harness 使用离线 fake 组件，验证评测流程与预设案例，不代表真实模型质量。配置模型后可运行 `python -m eval.harness --mode real --output data/eval/latest_real_report.json`；结果和错误记录方式见 [评测说明](docs/evaluation-report.md)。

## API 概览

| 接口 | 用途 |
| --- | --- |
| `GET /api/health` | 应用健康检查，不代表外部模型可用 |
| `POST /api/auth/register`、`POST /api/auth/login` | 注册与登录 |
| `GET /api/auth/me` | 当前用户 |
| `GET /api/auth/github/url`、`GET /api/auth/github/callback` | GitHub OAuth |
| `POST /api/chat/stream` | JWT 鉴权后的 SSE 聊天 |
| `GET /api/admin/users` | 管理员查看用户 |
| `PUT /api/admin/users/{user_id}/role`、`DELETE /api/admin/users/{user_id}` | 管理角色与用户 |
| `GET /api/admin/cache-stats`、`GET /api/admin/eval/latest` | 缓存统计与最近评测 |
| `GET /api/admin/observability/summary`、`GET /api/admin/observability/health` | 观测摘要与配置状态 |
| `GET /metrics` | Prometheus 指标 |

## 工程实践与边界

- **可评测：**离线与真实模式分开，覆盖 RAG、路由、缓存和降级案例；不将 fake 结果当作实际效果。
- **缓存隔离边界：**归一化、策略判断、精确负缓存、锁和 TTL 抖动分别承担职责。语义缓存依靠关键词和路由条件排除天气、报告、图片及可识别的个人上下文问题，无法完整检查对话历史或记忆；看似稳定知识问答的个性化追问仍可能被全局复用，不构成完整隔离保证。见 [架构说明](docs/architecture.md) 与 [缓存设计](docs/cache-interview-guide.md)。
- **可观测：**记录请求、工具调用、模型耗时与估算成本，提供指标和可配置 tracing；估算成本不等于服务商账单。见 [可观测性说明](docs/agent_observability_interview.md)。
- **已知限制：**图片工具使用共享临时文件，多用户并发上传需要进一步隔离。SQLite、本地记忆和 stdio 工具的边界见 [架构说明](docs/architecture.md)。

## 项目结构

```text
api/             路由、鉴权依赖、聊天服务
agent/           Supervisor、QA/Report/Image Agent、工具与记忆
auth/            SQLite 用户、JWT、OAuth
cache/           Redis、缓存策略、语义缓存与限流
config/          模型、向量库、认证、日志与观测配置
data/            知识资料、external/records.csv、运行时数据
eval/            离线与真实链路评测
mcp_server/      stdio 使用记录服务
model/           模型工厂与本地模型适配
observability/   指标、追踪与成本估算
prompts/         Agent 与 RAG 提示词
rag/             文档入库、检索与总结
tests/           Python 测试
utils/           配置、路径、日志等公共工具
web/             Vue 前端与前端测试
docs/            架构、运行、评测与设计说明
```

## 许可证

MIT License。
