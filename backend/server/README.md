# VLMForge Server

本目录包含 FastAPI API、ARQ Worker、LangGraph 工作流与 Alembic 迁移。API 与 Worker
共用 PostgreSQL、Redis 和 MinIO；三项依赖均为 readiness 必需项。

## 本地运行

在仓库根目录执行：

```bash
uv sync --frozen --package vlmforge-server
uv run --package vlmforge-server alembic -c backend/server/alembic.ini upgrade head
uv run --package vlmforge-server uvicorn app.main:app --app-dir backend/server --host 127.0.0.1 --port 8000
```

另开终端启动 Worker：

```bash
uv run --package vlmforge-server arq app.worker.settings.WorkerSettings
```

Worker 命令需要从 `backend/server` 目录运行，或设置
`PYTHONPATH=backend/server`。Replay Demo 可通过 `POST /api/v1/demo` 启动，不需要模型
API Key。Demo 使用 `app/assets/navy-hoodie.png` 中的项目专用合成零售图；素材来源见
`app/assets/ASSET_PROVENANCE.md`。

## 单样本结果与失败画廊

运行完成聚合后，`GET /api/v1/runs/{run_id}` 的 `data.summary` 会包含：

- `cases`：每个候选与样本组合中 `repeat_index` 最小的正式 Attempt，包含状态、Schema、
  Critical Rule、延迟、成本及费用来源；
- `failures`：按样本、候选、重复次数与 Attempt ID 确定性排序的失败详情，最多返回 100 条；
- `failure_summary`：记录失败总数、实际返回数、上限以及是否截断。

失败项的 `image_url` 指向：

```text
GET /api/v1/runs/{run_id}/attempts/{attempt_id}/images/{image_index}
```

该接口返回原始 `image/png`、`image/jpeg` 或 `image/webp` 二进制，不使用统一 JSON
响应包装。服务会同时校验 Run、Attempt、DatasetCase、图片序号和对象前缀；即使 v0.1
是本地无登录版本，也不会允许用其他 Run 的 Attempt ID 读取图片。响应使用
`Cache-Control: private, no-store` 与 `X-Content-Type-Options: nosniff`。

```bash
curl --fail --output failure.png \
  "http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/attempts/<ATTEMPT_ID>/images/0"
```

v0.1 无鉴权且只允许在受保护的本地环境使用。错误响应仍使用统一 JSON 包装：运行不存在为
`40430`，Attempt 不存在或不属于该 Run 为 `40450`，图片序号不存在为 `40451`，图片元数据
无效为 `40930`，MinIO 对象暂不可读为 `50330`。

Markdown、HTML 和 CSV 决策报告均展示覆盖率、Schema/Critical Rule 通过率、费用来源与
逐项淘汰原因；JSON 报告保留完整机器可读决策数据。可读报告会限制候选与原因文本大小，
并对 Markdown、HTML 与 CSV 公式注入分别转义。

## 必需环境变量

配置使用 `VLMFORGE_` 前缀。容器环境至少需要：

```dotenv
VLMFORGE_DATABASE_URL=postgresql+asyncpg://vlmforge:CHANGE_ME@vlmforge-postgres:5432/vlmforge
VLMFORGE_CHECKPOINT_DATABASE_URL=postgresql://vlmforge:CHANGE_ME@vlmforge-postgres:5432/vlmforge?connect_timeout=5
VLMFORGE_REDIS_URL=redis://vlmforge-redis:6379/0
VLMFORGE_MINIO_ENDPOINT=vlmforge-minio:9000
VLMFORGE_MINIO_ACCESS_KEY=CHANGE_ME
VLMFORGE_MINIO_SECRET_KEY=CHANGE_ME
VLMFORGE_MINIO_BUCKET=vlmforge
VLMFORGE_MINIO_SECURE=false
VLMFORGE_CORS_ORIGINS=["http://localhost:5173"]
```

真实模型密钥的变量名由 `CandidateSpec.api_key_env` 指定，例如
`OPENROUTER_API_KEY`。服务不会把密钥、图片、完整 Prompt 或模型原文写入事件和日志。

## 容器入口

以仓库根目录为 build context：

```bash
docker build -f backend/server/Dockerfile -t vlmforge-server:0.1.0 .
```

同一镜像支持三个 Compose 服务：

```text
API:       uvicorn app.main:app --host 0.0.0.0 --port 8000
Worker:    arq app.worker.settings.WorkerSettings
Migration: alembic -c alembic.ini upgrade head
```

API 与 Worker 启动时会用业务驱动执行 PostgreSQL `SELECT 1`，并对 Redis、MinIO
执行真实写读删检查；失败时非零退出。健康检查为 `/health/live` 与 `/health/ready`。

## 验证

在仓库根目录执行：

```bash
uv run --package vlmforge-server pytest backend/server/tests
uv run --package vlmforge-server ruff check backend/server
uv run --package vlmforge-server mypy backend/server/app
```

测试使用依赖替身和 Replay Adapter，不代表真实 PostgreSQL、Redis、MinIO 或付费 Provider
已经联通；Compose 集成测试必须在完整服务启动后另行执行。
