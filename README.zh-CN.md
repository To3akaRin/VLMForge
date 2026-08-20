# VLMForge

> 用你自己的图片、JSON Schema 和业务约束，在真实质量、延迟与成本限制下选出最适合上线的视觉模型，而不是盲信公共排行榜。

[![MIT License](https://img.shields.io/badge/license-MIT-0F766E.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-2563EB.svg)](pyproject.toml)
[![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-111827.svg)](backend/server/app/graph/builder.py)
[![Replay demo](https://img.shields.io/badge/demo-no_API_key-16A34A.svg)](#60-秒-replay-demo)

[English](README.md) · [API](API.md) · [评测方法](docs/methodology.md) · [架构](docs/architecture.md) · [路线图](docs/roadmap.md)

![VLMForge Replay 演示](docs/assets/demo.gif)

VLMForge 是面向结构化视觉提取场景的本地优先模型决策工作台。它把固定 Provider 路由、Structured Output 策略、模型参数、延迟和成本放在同一份冻结的 Prompt、Schema、图片预处理与私有数据契约上比较，而不是只比较抽象模型名。

系统先用硬约束淘汰不合格候选，再展示质量/成本/P95 三维 Pareto 前沿，并逐项解释推荐或淘汰原因。Schema 和 Critical Rule 失败永远不能被 LLM Judge 或不透明综合分覆盖。

## 为什么做 VLMForge

公共榜单适合发现模型，却无法回答：固定生产路由能否从你的私有商品图中提取字段、遵守跨字段规则、满足 P95 延迟并控制单样本预算。

VLMForge 把真实生产契约冻结成可复现运行：

- 私有图片数据集、Draft 2020-12 JSON Schema 与安全 JSONLogic 规则；
- JSON、Schema、规则、字段 F1、多次一致性和 Bootstrap 95% CI；
- `actual`、`estimated`、`unknown` 三类费用来源，缺失费用绝不按 0；
- 固定种子随机运行顺序、warm-up 单列、有限并发和明确失败分类；
- 先硬门禁，再计算质量/成本/P95 Pareto 前沿；
- 通过 LangGraph `interrupt()` / `Command(resume=...)` 实现可恢复匿名盲评；
- 可重放 SSE，以及 HTML、Markdown、JSON、CSV 报告；
- 无需 API Key 的 Replay Adapter，适用于演示、CI 和问题复现。

## 60 秒 Replay Demo

要求：Docker Desktop 或 Docker Engine + Compose v2。无需模型 Key。

```bash
git clone https://github.com/To3akaRin/VLMForge.git
cd VLMForge
cp .env.example .env
docker compose up --build -d
```

依赖 Ready 后打开 [http://localhost:4173](http://localhost:4173)，点击 **Start Replay demo**。

```bash
curl --fail http://localhost:8000/health/ready
curl --fail -X POST http://localhost:8000/api/v1/demo
```

确定性 Demo 会创建 20 个 Attempt：2 个候选、3 个样本、每样本 3 次正式重复，以及每候选 1 次 warm-up。低价但非法的候选会因 Schema 硬门禁被淘汰，合格候选获得推荐；报告同时展示失败证据和费用拆分。

CLI 只是同一 API 的薄客户端，不包含第二套执行逻辑：

```bash
uv sync --all-packages
uv run --package vlmforge vlmforge demo
uv run --package vlmforge vlmforge validate examples/retail-product-demo
uv run --package vlmforge vlmforge status RUN_ID --watch
uv run --package vlmforge vlmforge report RUN_ID --format markdown --output report.md
```

## 产品界面

| Pareto 决策 | 失败证据 | LangGraph 运行 |
| --- | --- | --- |
| ![Pareto 决策面板](docs/assets/screenshots/run-decision.png) | ![失败画廊](docs/assets/screenshots/failure-gallery.png) | ![LangGraph 运行图](docs/assets/screenshots/graph-run.png) |

[零售商品示例](examples/retail-product-demo)包含 4 张项目专用合成图片、期望 JSON、严格 Schema、跨字段规则和素材来源。它足够小，可以逐项代码审查；项目不会把它包装成公共榜单。

## 一次运行如何执行

```mermaid
flowchart LR
    A[冻结运行快照] --> B[模型能力预检]
    B --> C[生成固定种子运行矩阵]
    C --> D{Send warm-up}
    D --> E[Attempt 子图]
    E --> F[warm-up 汇合屏障]
    F --> S{Send 正式计分矩阵}
    S --> T[Attempt 子图]
    T --> U[确定性汇总]
    U --> G{启用人工盲评?}
    G -->|是| H[interrupt 匿名评审]
    H --> I[Command 恢复]
    G -->|否| J[应用硬约束]
    I --> J
    J --> K[计算 Pareto 前沿]
    K --> L[发布可解释报告]
```

Attempt 子图：

```text
准备输入 → 调用 Provider → 解析 JSON → Schema 校验
         → 业务规则 → 可选 Judge → 幂等持久化
```

LangGraph 检查点只保存 ID、状态和小摘要。图片、完整响应和报告制品保存在 MinIO，PostgreSQL 是业务真相。付费请求不承诺 exactly-once：Worker 在请求发出后消失且无法判断 Provider 是否执行时，恢复会把 Attempt 标记为 `uncertain`，不会自动再次扣费。

详细不变量见[架构文档](docs/architecture.md)与[评测方法](docs/methodology.md)。

## Candidate 加冻结任务契约

`CandidateSpec` 固定下列模型侧变量；运行快照另行冻结各候选共享的数据集、Prompt、Schema、规则与预处理契约：

```json
{
  "id": "openrouter-gemini-prod-route",
  "name": "Gemini on pinned production route",
  "adapter": "openrouter",
  "model": "google/gemini-2.5-flash",
  "provider_order": ["Google AI Studio"],
  "parameters": {"temperature": 0, "max_tokens": 800, "seed": 42},
  "structured_output": "native_only",
  "data_collection": "deny",
  "disable_cache": true,
  "allow_fallbacks": false,
  "timeout_seconds": 60,
  "concurrency": 2,
  "api_key_env": "OPENROUTER_API_KEY"
}
```

预检会报告 Provider 不支持的 Schema 关键字和模型参数。OpenRouter Adapter 固定 Provider 顺序、禁用 fallback 和缓存、拒绝数据收集，并在 Native 模式要求参数支持；系统记录实际路由元数据。图片以 Base64 Data URL 发送，不要求公开 URL。

## 与现有项目的边界

| 项目 | 主要定位 | VLMForge 的差异 |
| --- | --- | --- |
| [Promptfoo](https://github.com/promptfoo/promptfoo) | 通用 LLM 评测、红队、CLI 与 CI | 聚焦私有视觉结构化提取和可解释上线决策。 |
| [Langfuse](https://github.com/langfuse/langfuse) | AI 可观测性、追踪、Prompt 管理、数据集和评测 | VLMForge 是选型工作台，不是可观测平台。 |
| [Phoenix](https://github.com/Arize-ai/phoenix) | AI 可观测性与评测 | 冻结图片/Schema/规则/Provider 候选，并执行运营硬门禁。 |
| [VLMEvalKit](https://github.com/open-compass/VLMEvalKit) | 大量 VLM 与公共学术数据集 | 优化团队私有业务图片及 Structured Output 合同。 |

这些项目可以互补。VLMForge 不做公共排行榜、追踪后端、模型托管或红队套件。

## 技术栈与目录

- Web：Vue 3、TypeScript、Vite、Tailwind、ECharts、TanStack Query、Pinia。
- API：FastAPI、Pydantic v2、SQLAlchemy、Alembic、httpx、Loguru。
- 编排：LangGraph `Send`、`AsyncPostgresSaver`、`interrupt` 与恢复。
- 任务和数据：ARQ、Redis、PostgreSQL、MinIO。
- 工具：UV、pnpm、Pytest、Ruff、strict Mypy、Vitest、Playwright、Docker Compose。

```text
VLMForge/
├── backend/package/vlmforge/   # 类型化评测内核、Adapter、CLI
├── backend/server/             # FastAPI、LangGraph、Worker、存储
├── web/                        # Vue 决策工作台
├── examples/retail-product-demo/
├── docs/                       # 规格、ADR、架构、方法学
├── docker/                     # 静态 Web 镜像与反向代理
└── compose.yaml                # v0.1 唯一支持的部署拓扑
```

## 本地开发

支持 Python 3.12 与 Node.js 22。

```bash
uv sync --all-packages
uv run pytest
uv run ruff check backend
uv run mypy backend/package/vlmforge/src
PYTHONPATH=backend/server uv run mypy backend/server/app

cd web
corepack enable
pnpm install --frozen-lockfile
pnpm lint
pnpm test
pnpm build
pnpm test:e2e
```

环境变量、迁移、Readiness 和运维检查见[部署文档](docs/deployment.md)，REST/SSE 请求和 curl 示例见 [API.md](API.md)。

## 安全与隐私边界

- v0.1 是可信本地单工作区，无登录；不得直接暴露到公网。
- 数据集 ZIP 拒绝路径穿越、符号链接、超量解压、损坏图片和契约外文件。
- 业务规则只执行有预算限制的 JSONLogic 白名单，不执行 Python 或 Shell。
- Provider Key 仅通过环境变量名引用，不出现在事件和日志中。
- SSE 只传 ID、状态、进度和安全摘要，不传图片、Prompt、Token 或完整模型输出。
- `.env` 已忽略，`.env.example` 只含占位符；本地版按要求不使用 Docker Secret。

安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。

## v0.1 明确不做

SaaS/多租户、登录权限、公共榜单、训练/微调、GPU 调度、模型托管、视频/音频/PDF/RAG、Agent 聊天、红队和自动 Prompt 优化。

当前只支持 Docker Compose。真实付费 Provider Smoke 必须显式启用，默认 CI 永远不会执行。

## 参与贡献

先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)、[实施规格](docs/specs/v0.1-implementation.md)和 `good first issue`。修改评测语义时，必须在同一 PR 中补测试并同步 Methodology/ADR。

项目采用 MIT License，版本记录见 [CHANGELOG.md](CHANGELOG.md)。
