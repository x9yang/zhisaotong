# GitHub 面试作品集整理 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 MultiMindAgent 整理为无敏感信息、可复现、可快速评估的公开 GitHub 面试作品集仓库。

**Architecture:** 不改变 FastAPI、Vue 或 Agent 业务链路。以 README 作为面试官入口，补充架构与运行文档；现有 YAML 配置继续由 `utils/config_handler.py` 的环境变量覆盖机制加载。GitHub Actions 在独立的 Ubuntu 环境中验证 Python 测试、前端测试和构建。

**Tech Stack:** Python 3.11、pytest、FastAPI、Vue 3、Vite、Node.js 20、GitHub Actions、Markdown、YAML。

---

## 文件结构

- 修改：`README.md` — 项目入口和三分钟阅读路线。
- 修改：`config/rag.yml`、`config/auth.yml`、`config/agent.yml` — 消除已跟踪的凭据和本地专属默认值。
- 修改：`.gitignore` — 排除运行时数据、密钥和工具缓存。
- 新建：`.env.example` — 公开配置模板。
- 新建：`docs/architecture.md`、`docs/running-locally.md` — 可追溯的设计与运行说明。
- 新建：`LICENSE`、`CONTRIBUTING.md`、`SECURITY.md` — 开源使用、安全与协作规则。
- 新建：`.editorconfig`、`.github/workflows/ci.yml`、`.github/ISSUE_TEMPLATE/*`、`.github/pull_request_template.md` — 质量基线与 GitHub 协作入口。
- 新建：`tests/test_public_configuration.py` — 防止公开配置重新写入实值。

### Task 1: 移除公开配置中的凭据

**Files:**
- Create: `.env.example`
- Create: `tests/test_public_configuration.py`
- Modify: `config/rag.yml`
- Modify: `config/auth.yml`
- Modify: `config/agent.yml`
- Modify: `.gitignore`

- [ ] **Step 1: 写出会失败的公开配置测试。**

```python
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_public_configuration_uses_environment_placeholders():
    assert 'chat_api_key: "${CHAT_API_KEY}"' in (ROOT / "config/rag.yml").read_text(encoding="utf-8")
    assert 'embedding_api_key: "${EMBEDDING_API_KEY}"' in (ROOT / "config/rag.yml").read_text(encoding="utf-8")
    assert 'jwt_secret: "${JWT_SECRET}"' in (ROOT / "config/auth.yml").read_text(encoding="utf-8")
    assert 'gaodekey: "${GAODE_KEY}"' in (ROOT / "config/agent.yml").read_text(encoding="utf-8")
```

- [ ] **Step 2: 运行测试，确认当前提交因固定值而失败。**

Run: `pytest tests/test_public_configuration.py -q`  
Expected: FAIL，至少一个公开配置字段不是环境变量占位符。

- [ ] **Step 3: 将配置替换为环境变量占位符，并创建安全模板。**

`config/rag.yml` 中的 `chat_api_key` 和 `embedding_api_key` 分别写为 `${CHAT_API_KEY}` 和 `${EMBEDDING_API_KEY}`；`config/auth.yml` 的 `jwt_secret` 写为 `${JWT_SECRET}`；`config/agent.yml` 的 `gaodekey` 写为 `${GAODE_KEY}`。`.env.example` 应列出聊天、Embedding、JWT、GitHub OAuth、高德、Redis 与本地模型相关变量，所有值均为不可用示例或空值。`.gitignore` 应排除 `.env.*`（保留 `.env.example`）、`data/chroma_cache_benchmark/`、`.pytest_cache/`、覆盖率和本地编辑器目录。

- [ ] **Step 4: 运行公开配置测试和全部 Python 测试。**

Run: `pytest tests/test_public_configuration.py -q; pytest -q`  
Expected: 两个命令均通过。

- [ ] **Step 5: 提交安全配置变更。**

```bash
git add .env.example .gitignore config/rag.yml config/auth.yml config/agent.yml tests/test_public_configuration.py
git commit -m "security: remove credentials from tracked configuration"
```

### Task 2: 建立面试官阅读入口

**Files:**
- Modify: `README.md`
- Create: `docs/architecture.md`
- Create: `docs/running-locally.md`

- [ ] **Step 1: 根据真实调用路径编写 README。**

README 必须依次包含：中文名称与英文一句话简介；项目问题与成果；三分钟阅读路线；核心能力；Mermaid 架构图；技术栈；快速开始；验证命令；API 表；工程化实践；项目结构；深度文档索引；MIT 许可证说明。图中只能出现仓库实际使用的 Vue、FastAPI、Supervisor、QA/Report/Image Agent、RAG/Chroma、MCP、Redis、SQLite 和 SSE。

- [ ] **Step 2: 编写架构与本地运行文档。**

`docs/architecture.md` 解释请求从 Vue 到 SSE 响应的链路、Agent 分流、知识检索、缓存隔离、认证和模拟 MCP 数据服务。`docs/running-locally.md` 说明 Python 与 Node 版本、环境变量、Redis 的可选性、开发/生产启动方式、运行测试、重建向量库和常见失败排查。所有命令必须与 `requirements.txt`、`web/package.json` 和现有入口一致。

- [ ] **Step 3: 审核 Markdown 的链接、标题和事实。**

Run: `rg -n '<[^>]+>' README.md docs/architecture.md docs/running-locally.md`  
Expected: 不输出占位文本；人工确认链接均指向存在的文件。

- [ ] **Step 4: 提交展示文档。**

```bash
git add README.md docs/architecture.md docs/running-locally.md
git commit -m "docs: polish GitHub project showcase"
```

### Task 3: 增加公开仓库治理文件

**Files:**
- Create: `LICENSE`
- Create: `CONTRIBUTING.md`
- Create: `SECURITY.md`
- Create: `.editorconfig`
- Create: `.github/ISSUE_TEMPLATE/bug_report.md`
- Create: `.github/ISSUE_TEMPLATE/feature_request.md`
- Create: `.github/pull_request_template.md`

- [ ] **Step 1: 创建 MIT 许可证与协作说明。**

`LICENSE` 使用完整 MIT 文本，版权人写作 `xzy`，年份为 2026。`CONTRIBUTING.md` 说明分支命名、提交格式、启动测试和不提交密钥/构建产物的要求。`SECURITY.md` 说明不要公开提交凭据、使用 GitHub 私密安全报告或仓库所有者联系方式报告漏洞，并要求凭据疑似泄露后先在服务商撤销再清理 Git 历史。

- [ ] **Step 2: 创建 GitHub 模板和统一编辑器规则。**

bug 模板要求复现步骤、预期/实际行为、日志脱敏；feature 模板要求问题、建议方案和替代方案；PR 模板要求变更概述、测试与安全检查。`.editorconfig` 使用 UTF-8、LF、末尾换行、四空格的 Python/YAML、两空格的 JSON/前端代码和 Markdown 软换行。

- [ ] **Step 3: 审核治理文件。**

Run: `rg -n -i '(api[_-]?key|secret|password|token)\s*[:=]\s*[^${\s#][^\s#]{7,}' LICENSE CONTRIBUTING.md SECURITY.md .github .editorconfig`  
Expected: 不输出疑似实值凭据。

- [ ] **Step 4: 提交治理文件。**

```bash
git add LICENSE CONTRIBUTING.md SECURITY.md .editorconfig .github
git commit -m "chore: add open-source contribution standards"
```

### Task 4: 自动验证公开仓库

**Files:**
- Create: `.github/workflows/ci.yml`

- [ ] **Step 1: 添加 CI 工作流。**

工作流在 `push` 与 `pull_request` 触发，Python job 使用 Python 3.11 安装 `requirements.txt` 并运行 `pytest -q`；web job 使用 Node 20，在 `web/` 目录运行 `npm ci`、`npm run test:unit` 和 `npm run build`。不要添加无法从公开仓库获取的服务依赖或访问真实模型 API 的步骤。

- [ ] **Step 2: 验证 YAML 结构与本地命令。**

Run: `python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml', encoding='utf-8')); print('workflow YAML valid')"; npm --prefix web run test:unit; npm --prefix web run build`  
Expected: 输出 `workflow YAML valid`，前端测试和构建均通过。

- [ ] **Step 3: 提交 CI。**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: validate backend and frontend"
```

### Task 5: 最终安全核验与公开发布

**Files:**
- Verify: 全部已跟踪文件与 Git 历史

- [ ] **Step 1: 运行完整验证。**

Run: `pytest -q; npm --prefix web run test:unit; npm --prefix web run build`  
Expected: 全部通过。

- [ ] **Step 2: 扫描当前树中的实值凭据。**

Run: `rg -n -i --glob '!data/**' --glob '!web/node_modules/**' '(api[_-]?key|secret|password|token)\s*[:=]\s*[^${\s#][^\s#]{7,}' .`  
Expected: 仅出现代码中的变量名、文档中的安全说明或测试断言；不得出现可用凭据。

- [ ] **Step 3: 创建无历史凭据的发布分支。**

在确认所有暴露凭据已在对应服务商撤销后，创建一个 orphan 分支并从当前安全工作树建立单一根提交：`git switch --orphan public-main`，`git add -A`，`git commit -m "chore: publish clean project history"`。不得删除当前 `codex/agent-observability-b` 分支；该分支作为本地历史备份保留。

- [ ] **Step 4: 强制更新远程 main 并验证。**

Run: `git push --force-with-lease frist public-main:main; git ls-remote --heads frist main`  
Expected: 远程 `main` 指向新根提交，且 GitHub 页面可公开访问并正确渲染 README。

- [ ] **Step 5: 记录发布状态。**

向用户报告提交哈希、测试结果、远程仓库链接，并明确提醒其立即在模型服务商撤销已暴露的密钥。
