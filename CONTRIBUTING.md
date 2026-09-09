# 贡献指南

感谢你的贡献。请从最新主分支创建 `codex/<topic>` 分支，并保持每个提交聚焦于一个可审阅的改动。

提交信息采用 Conventional Commits 风格，例如 `feat: add search filter`、`fix: handle empty input` 或 `docs: clarify setup`。

提交拉取请求前，请运行：

```bash
python -m pytest -q
npm --prefix web run test:unit
npm --prefix web run build
```

请勿提交凭据、密钥、令牌或其他敏感信息；也不要提交运行时数据、日志、缓存、依赖目录或构建产物。问题描述和日志示例应先完成脱敏。
