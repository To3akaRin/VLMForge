# VLMForge v0.1 架构

## 架构目标

VLMForge 的架构围绕一个问题设计：当评测包含私有图片、付费 Provider、人工暂停和失败恢复时，怎样让“推荐结果”可复现、可审计且不会因为恢复机制重复扣费。

v0.1 是可信本地单工作区，无登录，只支持 Docker Compose。PostgreSQL 是业务真相，Redis 负责队列、实时通知和取消信号，MinIO 存储图片、模型原文与导出制品，LangGraph 负责编排和可恢复控制流。

## 系统拓扑

```mermaid
flowchart TB
    U[Browser / CLI] --> W[vlmforge-web<br/>Vue 3 + Nginx]
    U --> A[vlmforge-api<br/>FastAPI]
    W --> A
    A --> P[(vlmforge-postgres<br/>business truth)]
    A --> R[(vlmforge-redis<br/>ARQ + SSE notify)]
    A --> M[(vlmforge-minio<br/>images + artifacts)]
    R --> K[vlmforge-worker<br/>ARQ]
    K --> G[LangGraph run graph]
    G --> P
    G --> R
    G --> M
    G --> O[Provider adapters]
    O --> OR[OpenRouter]
    O --> OC[OpenAI-compatible]
    O --> RP[Replay fixtures]
```

Compose 中所有服务和容器统一使用 `vlmforge-*` 前缀：`web`、`api`、`worker`、`migration`、`postgres`、`redis`、`minio`。

## 代码边界

| 目录 | 职责 | 禁止承担的职责 |
| --- | --- | --- |
| `backend/package/vlmforge` | 共享 Pydantic 类型、数据集契约、确定性评测、决策算法、Provider Adapter、CLI 薄客户端 | HTTP 路由、数据库事务、后台调度 |
| `backend/server/app/api` | FastAPI 路由和请求/响应转换 | 评测算法、SQL 细节 |
| `backend/server/app/services` | 用例、事务边界、Graph 节点调用的业务操作 | 组件渲染、重复实现评测内核 |
| `backend/server/app/graph` | State、节点注册、条件边、Send、Interrupt | 图片/完整响应进入 State |
| `backend/server/app/repositories` | SQLAlchemy 查询与持久化 | HTTP、Provider 调用 |
| `web` | 数据集、实验、运行、盲评与报告工作台 | 服务端评测逻辑 |

公开扩展协议是 `ProviderAdapter.discover/validate/invoke` 与 `Evaluator.evaluate`。跨层共享的公开类型集中在 `vlmforge.domain.models`。

## LangGraph 主图

```mermaid
flowchart LR
    S([START]) --> L[load_snapshot]
    L --> P[preflight]
    P --> M[plan_attempts]
    M --> W{Send warm-up IDs}
    W --> A1[run_attempt warm-up subgraph]
    A1 --> B[begin_scored barrier]
    B --> D{Send scored attempt IDs}
    D --> A2[run_attempt scored subgraph]
    A2 --> G[aggregate after scored fan-in]
    G --> H{human_review}
    H -->|disabled| C[apply_gates]
    H -->|enabled| I[interrupt]
    I -->|Command resume| C
    C --> F[compute_pareto]
    F --> R[publish_report]
    R --> E([END])
```

主图以 `run_id` 作为 LangGraph `thread_id`，生产检查点使用 `AsyncPostgresSaver`。Graph State 只包含 ID、状态、Attempt ID 列表、进度和指标摘要。主图先 `Send` 每个候选的 warm-up，经过 `begin_scored` fan-in 屏障确认全部 warm-up 收尾后，才 `Send` 正式计分矩阵；两阶段不会并行混跑。`Send` 分支的 reducer 只合并已完成 Attempt ID，不合并图片、完整输出或大对象。

所有节点分别放在 `graph_node/` 或 `attempt_graph_node/`，`builder.py` 只注册节点、边和条件路由。外部操作位于 Service/Adapter 中，便于测试、计时、日志脱敏与恢复。

## Attempt 子图与幂等性

```mermaid
flowchart LR
    A[prepare_attempt] --> B[invoke_provider]
    B --> C[parse_output]
    C --> D[validate_schema]
    D --> E[evaluate_rules]
    E --> F[evaluate_judge]
    F --> G[persist_attempt]
```

Attempt 由唯一键 `(run_id, case_id, candidate_id, repeat_index, warmup)` 标识。任何终态 Attempt 在恢复时直接复用。

付费 Provider 调用采用 `prepared → invoking → invoked/terminal` 哨兵：

1. 调用前先把 `invoking` 提交到 PostgreSQL。
2. 明确未完成的 429/503 才按 `Retry-After` 有限重试，最多三次。
3. 如果 Worker 在 `invoking` 后消失，恢复无法证明 Provider 是否已执行，Attempt 转为 `uncertain`。
4. `uncertain` 不自动重试，也不计为成功；用户可以在报告中看到该缺口。
5. 取消运行只阻止后续调度，已发请求允许收尾。

该语义是 at-most-one-automatic-paid-dispatch，而不是无法兑现的 exactly-once 声明。

## 数据模型与制品

PostgreSQL 保存数据集/样本元数据、实验、候选、运行快照、Attempt、Evaluation、事件、评审和报告索引。运行创建时冻结：

- 数据集 digest、Prompt、Schema、规则；
- CandidateSpec 与固定路由；
- repeats、warm-up、并发和随机种子；
- 硬门禁、主目标和 tie-breaker；
- 可追溯的成本来源。

MinIO 保存数据集图片、原始响应和导出报告。对象表记录 SHA-256、MIME、大小和关联 ID。LangGraph Checkpoint 不保存这些大对象。

Redis 不承担业务真相：它只负责 ARQ 入队、运行取消键和 SSE 实时唤醒。SSE 事件本体先写 PostgreSQL并获取单调 `sequence`，再向 Redis 发布通知，因此 Redis 消息丢失不会破坏 `Last-Event-ID` 重放。

## 匿名人工评审

`prepare_review` 生成稳定随机化的匿名选项与服务器私有映射。Graph 调用 `interrupt()` 后进入 `waiting_review`，同时把 `review_id` 与状态写入运行摘要，因此刷新页面不依赖瞬时 SSE 事件也能回到同一任务。评审端看到输入图、输出内容和不透明 `option_id`，但看不到候选身份；输入图沿用运行范围校验的 Attempt 图片接口并设置 `private, no-store`。提交 `case_id + winner_option_id` 后，服务端校验选项属于该样本，持久化决定，再通过 ARQ 发送 `Command(resume=payload)` 恢复同一 `thread_id`。

评审提交具有唯一键和重复提交语义；刷新页面不会创建第二个任务。

在 `waiting_review` 阶段取消运行会直接写入 `cancelled` 终态和持久化事件，不需要用伪造的评审结果恢复 Graph；运行中的取消仍只阻止尚未发出的外部请求，已经发出的请求允许收尾。

## 健康门禁

API 与 Worker 启动都必须：

1. 使用业务同款 `asyncpg` 驱动和连接参数；
2. 单次连接超时 5 秒，最多 12 次有限重试；
3. 实际执行 `SELECT 1`；
4. 对 Redis 执行 `PING + set/get/delete`；
5. 对 MinIO 执行 `put/get/delete`。

任一必需依赖失败，进程非零退出。`/health/live` 只表示进程存活；`/health/ready` 才表示三项真实依赖可用。

## 隐私与信任边界

- v0.1 无登录，API/Web 只能运行在可信本机或受保护内网。
- ZIP 导入限制 MIME、压缩展开大小、文件数量、像素数并阻止 Zip Slip/符号链接逃逸。
- JSONLogic 为白名单解释器，有深度和运算预算，不执行动态代码。
- Provider Key 只从 Candidate 指定的环境变量读取；日志、SSE 和错误响应不记录 Key、图片、完整 Prompt 或完整响应。
- OpenRouter Adapter 固定 Provider 顺序并关闭 fallback/cache，默认 `data_collection=deny`；实际路由写入安全元数据。

## 关键 ADR

- [0001：Schema-first 评测](adr/0001-schema-first-evaluation.md)
- [0002：LangGraph 与 ARQ 边界](adr/0002-langgraph-arq-boundary.md)
- [0003：本地单工作区](adr/0003-local-single-workspace.md)
