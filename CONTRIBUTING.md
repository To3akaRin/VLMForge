# Contributing / 贡献指南

感谢你改进 VLMForge。项目接受中英文 Issue 与 Pull Request；代码标识符使用英文，面向维护者的说明和核心文档优先使用简体中文，README 同时维护英文入口与中文镜像。

## Before coding / 开始编码前

1. 阅读 `README.md`、`docs/specs/v0.1-implementation.md`、`docs/terminology.md` 与相关 ADR。
2. 搜索已有 Issue，确认问题没有重复。
3. 对评测语义、公共类型、API、目录或部署拓扑变更，先在 Issue 中写清业务术语、边界、例外和验收标准。
4. 人审规格后再编码；项目不使用 OpenSpec。

## Development flow / 开发流程

```text
初始化上下文
→ 澄清术语、边界、例外、验收
→ 人审规格
→ TDD 小步实现
→ test / lint / typecheck / build / checklist
→ 同步文档、CHANGELOG 与 ADR
```

推荐分支名：

- `feat/<short-topic>`
- `fix/<short-topic>`
- `docs/<short-topic>`
- `test/<short-topic>`

提交信息采用 Conventional Commits，例如：

```text
feat(graph): persist blind-review interrupt
fix(provider): mark ambiguous dispatch uncertain
docs(methodology): define unknown cost gate
```

## Local setup / 本地环境

```bash
uv sync --all-packages
cd web
corepack enable
pnpm install --frozen-lockfile
```

基础设施只支持 Docker Compose：

```bash
cp .env.example .env
docker compose up --build -d
curl --fail http://127.0.0.1:8000/health/ready
```

不要提交 `.env`、真实密钥、私有图片、真实客户 Prompt 或未脱敏 Provider 响应。

## Test-driven changes / TDD

先写能复现问题或描述新行为的测试，确认失败，再实现最小改动。提交 PR 前执行：

```bash
uv run pytest
uv run ruff check backend
uv run mypy backend/package/vlmforge/src
PYTHONPATH=backend/server uv run mypy backend/server/app

cd web
pnpm lint
pnpm test
pnpm build
pnpm test:e2e
```

修改 Compose 时额外执行：

```bash
docker compose config --quiet
./scripts/compose-smoke.sh
```

默认测试不得调用付费 Provider。真实 Smoke 必须显式 opt-in，并由执行者自行控制预算。

## Architectural rules / 架构规则

- `vlmforge` Python 包保存确定性算法和稳定公开类型；API/Worker 不复制算法。
- LangGraph 节点必须独立放在 `graph_node/` 或 `attempt_graph_node/`；构建文件只注册节点与边。
- Graph State 只保存 ID、状态和摘要，不保存图片、完整响应或报告。
- 付费请求恢复无法确认时必须是 `uncertain`，禁止自动二次扣费。
- 成本缺失必须是 `unknown`，禁止按 0 处理。
- Schema/Critical Rule 失败不能被 Judge 或人工评审覆盖。
- 新 API 使用统一响应、BusinessException、request ID，并同步 `API.md`。
- 新环境变量同步 `.env.example`、README 和部署文档。

## Pull request checklist

- [ ] Issue/规格说明了完成标准和非目标。
- [ ] 新行为有失败优先的测试。
- [ ] Python 与前端验证全部通过。
- [ ] 无密钥 Replay 路径仍可运行。
- [ ] 日志/SSE 未泄漏图片、Prompt、响应或密钥。
- [ ] 公共类型、API、配置、部署和目录变更已同步文档。
- [ ] 用户可见变更已写入 `CHANGELOG.md`。
- [ ] 评测语义或架构决策已更新 Methodology/ADR。
- [ ] UI 变更附桌面和移动端截图，并说明与设计基线的差异。

## Good first issues

适合首次贡献的范围：补充安全数据集夹具、增加纯函数 Evaluator 测试、改善错误说明、完善无障碍标签、修复文档链接、为 Adapter 契约增加录制响应。不要在首个 PR 中重写公共类型或决策算法。

## English summary

Read the specification and ADRs first, clarify acceptance criteria in an issue, use TDD, keep deterministic logic in the Python kernel, keep large artifacts out of LangGraph state, and update documentation in the same PR. Default tests must never call paid providers or include private data.
