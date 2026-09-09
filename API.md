# VLMForge API v0.1

本文档描述当前 FastAPI 服务已经实现的 HTTP 接口。字段名、路径、约束和错误码以代码中的 Router、Pydantic Schema 与异常处理器为准。

## 1. 基本约定

### 1.1 地址与版本

- 本地默认地址：`http://127.0.0.1:8000`
- 业务 API 前缀：`/api/v1`
- 健康检查不带业务前缀：`/health/live`、`/health/ready`
- Swagger UI：`/docs`
- OpenAPI JSON：`/openapi.json`

下文命令默认先设置：

```bash
BASE_URL=http://127.0.0.1:8000
```

### 1.2 无登录边界

v0.1 是本地单工作区版本，当前没有用户、登录、会话、API Token 或权限校验。所有接口均不需要 `Authorization` 请求头。这不代表接口适合暴露到公网：默认服务仅绑定 `127.0.0.1`，部署时应继续限制在可信主机或可信内网，并由外部反向代理承担访问控制。

模型密钥不会通过本 API 传入。候选配置只提交环境变量名，例如 `"api_key_env": "OPENROUTER_API_KEY"`；真实密钥必须存在于 API/Worker 进程环境中。

### 1.3 请求追踪

客户端可以发送 `X-Request-ID`。未发送时服务端自动生成 UUID。所有 HTTP 响应都会返回 `X-Request-ID`；错误响应的 `data.request_id` 也包含该值。

### 1.4 统一成功响应

除 SSE 事件流外，成功响应均为：

```json
{
  "code": 200,
  "status": true,
  "msg": "success",
  "data": {}
}
```

分页数据放在 `data` 中：

```json
{
  "pageNo": 1,
  "pageSize": 20,
  "total": 1,
  "list": []
}
```

### 1.5 统一错误响应

业务错误、参数错误和系统错误均使用同一结构：

```json
{
  "code": 42200,
  "status": false,
  "msg": "请求参数校验失败",
  "data": {
    "request_id": "b21a9872-4c18-46cf-a45e-bcbb63bf97cc",
    "details": [
      {
        "loc": ["body", "spec", "name"],
        "msg": "String should have at least 1 character",
        "type": "string_too_short"
      }
    ]
  }
}
```

`details` 仅在异常提供明细时出现。通用错误码如下：

| HTTP | `code` | 含义 |
|---:|---:|---|
| 404 | `40400` | 接口不存在 |
| 405 | `40500` | 请求方法不允许 |
| 413 | `41300` | 请求体过大；数据集上传自身使用 `41301` |
| 415 | `41500` | 不支持的媒体类型；数据集上传自身使用 `41501` |
| 422 | `42200` | Path、Query、Header 或 Body 未通过 Pydantic/FastAPI 校验 |
| 500 | `50000` | 未处理的服务内部错误 |

## 2. 公共请求模型

### 2.1 `DatasetManifest`

`dataset.yaml` 对应字段：

| 字段 | 类型 | 必填/默认 | 约束或含义 |
|---|---|---|---|
| `schema_version` | integer | 默认 `1` | 当前只接受 `1` |
| `name` | string | 必填 | 1～120 字符 |
| `version` | string | 必填 | 1～40 字符 |
| `description` | string | 默认空串 | 最多 2000 字符 |
| `prompt_path` | string | 必填 | 数据集内 Prompt 相对路径 |
| `schema_path` | string | 必填 | 数据集内 JSON Schema 相对路径 |
| `rules_path` | string/null | 默认 `null` | 数据集内业务规则相对路径 |
| `cases_path` | string | 默认 `cases.jsonl` | 样本文件相对路径 |
| `image_preprocessing_version` | string | 默认 `v1` | 图片预处理版本标识 |

### 2.2 `DatasetCase`

`cases.jsonl` 每行对应一个对象：

| 字段 | 类型 | 必填/默认 | 约束或含义 |
|---|---|---|---|
| `case_id` | string | 必填 | 1～160 字符，同一数据集内唯一 |
| `images` | string[] | 必填 | 1～16 张图片的相对路径 |
| `variables` | object | 默认 `{}` | 注入 Prompt 的输入变量 |
| `expected` | object/null | 默认 `null` | 期望结构化输出；为空时没有字段标签 |
| `tags` | string[] | 默认 `[]` | 样本标签 |

### 2.3 `CandidateSpec`

请求模型拒绝未知字段。

| 字段 | 类型 | 必填/默认 | 约束或含义 |
|---|---|---|---|
| `id` | string | 必填 | 1～120 字符；实验内唯一 |
| `name` | string | 必填 | 1～160 字符 |
| `adapter` | enum | 必填 | `openrouter`、`openai_compatible`、`replay` |
| `model` | string | 必填 | 1～240 字符 |
| `base_url` | HTTP URL/null | 默认 `null` | `openai_compatible` 必填；不得内嵌用户名或密码 |
| `api_key_env` | string/null | 默认 `null` | 环境变量名，匹配 `^[A-Z][A-Z0-9_]*$`；Replay 禁止设置 |
| `provider_order` | string[] | 默认 `[]` | OpenRouter 运行时必须且只能固定一个 Provider |
| `parameters` | object | 默认 `{}` | 固定模型参数；不得覆盖 Adapter 保留字段 |
| `structured_output` | enum | 默认 `native_preferred` | `native_only`、`native_preferred`、`prompt_only` |
| `data_collection` | enum | 默认 `deny` | `allow` 或 `deny`；OpenRouter 运行要求 `deny` |
| `disable_cache` | boolean | 默认 `true` | OpenRouter 运行要求 `true` |
| `allow_fallbacks` | boolean | 默认 `false` | OpenRouter 运行要求 `false` |
| `timeout_seconds` | number | 默认 `60` | `0 < value <= 600` |
| `concurrency` | integer | 默认 `2` | 1～32；必须与实验协议的 `concurrency_per_candidate` 相同，Worker 将其作为候选并发上限 |
| `pricing_override` | object/null | 默认 `null` | 可含非负的 `prompt_per_token_usd`、`completion_per_token_usd`、`per_request_usd`、`per_image_usd` |

### 2.4 `ExperimentSpec`

请求模型拒绝未知字段。

| 字段 | 类型 | 必填/默认 | 约束或含义 |
|---|---|---|---|
| `schema_version` | integer | 默认 `1` | 当前只接受 `1` |
| `name` | string | 必填 | 1～160 字符 |
| `dataset_id` | string | 必填 | 1～120 字符，必须引用已导入数据集 |
| `candidates` | `CandidateSpec[]` | 必填 | 1～32 个，`id` 不得重复 |
| `protocol` | object | 有默认值 | 见下表 |
| `decision` | object | 必填 | 硬约束与推荐目标 |
| `human_review` | boolean | 默认 `false` | 是否在自动聚合后进入匿名盲评 |

`protocol`：

| 字段 | 默认值 | 约束 |
|---|---:|---|
| `repeats_per_case` | `3` | 1～20 |
| `warmup_requests_per_candidate` | `1` | 0～10 |
| `concurrency_per_candidate` | `2` | 1～32；所有候选的 `concurrency` 必须与它相同，否则 ExperimentSpec 校验失败 |
| `random_seed` | `42` | integer |

`decision.gates` 支持：

- `min_schema_pass_rate`：0～1 或 `null`
- `min_critical_rule_pass_rate`：0～1 或 `null`
- `min_coverage`：0～1 或 `null`
- `max_p95_latency_ms`：正数或 `null`
- `max_cost_per_success_usd`：非负数或 `null`

`decision.objective` 为 `cost`、`latency` 或 `quality`；`decision.tie_breakers` 为相同枚举的数组，默认 `["latency"]`。

## 3. 健康检查

### 3.1 检查进程存活

- 名称：Liveness
- 方法与路径：`GET /health/live`
- 参数/请求体：无
- 成功响应：统一响应，`data` 为 `{"status":"alive"}`
- 错误码：仅可能出现通用 `50000`

```bash
curl -sS "$BASE_URL/health/live"
```

### 3.2 检查必需依赖

- 名称：Readiness
- 方法与路径：`GET /health/ready`
- 参数/请求体：无
- 成功响应：统一响应；`data.dependencies` 分别报告 PostgreSQL、Redis、MinIO
- 错误码：依赖未就绪时 HTTP 状态为 `503`，但当前响应仍由成功壳生成，因而 `code=200`、`status=true`、`msg="not ready"`；这不是业务异常码。检查过程异常时可能返回通用 `50000`

就绪示例：

```json
{
  "code": 200,
  "status": true,
  "msg": "ready",
  "data": {
    "status": "ready",
    "dependencies": {"postgres": true, "redis": true, "minio": true}
  }
}
```

```bash
curl -sS -i "$BASE_URL/health/ready"
```

## 4. 数据集

### 4.1 校验数据集 ZIP

- 名称：校验数据集，不持久化
- 方法与路径：`POST /api/v1/datasets/validate`
- 参数/请求体：`multipart/form-data`，必填文件字段 `file`
- 允许的上传 Content-Type：`application/zip`、`application/x-zip-compressed`、`application/octet-stream`
- 成功响应：统一响应；`data` 为 `DatasetValidationResult`

`DatasetValidationResult` 字段：`valid`、`manifest`、`digest`、`case_count`、`image_count`、`warnings`。

错误码：

| HTTP | `code` | 场景 |
|---:|---:|---|
| 413 | `41301` | 上传字节数超过配置上限 |
| 415 | `41501` | 文件 Content-Type 不在允许列表 |
| 422 | `42210` | ZIP、目录契约、路径、图片、Schema、规则或 cases 无效 |
| 422 | `42200` | 缺少 `file` 等请求格式错误 |

ZIP 成员 CRC 校验失败时也返回 HTTP 422 / `42210`，消息为 `ZIP 文件内容损坏: <文件名>`；请重新生成或下载 ZIP 后重试。

```bash
curl -sS -X POST "$BASE_URL/api/v1/datasets/validate" \
  -F 'file=@./retail-dataset.zip;type=application/zip'
```

### 4.2 导入数据集 ZIP

- 名称：导入并持久化数据集
- 方法与路径：`POST /api/v1/datasets`
- 参数/请求体：`multipart/form-data`，必填文件字段 `file`
- 成功响应：统一响应；`data` 为 `DatasetSummary`

`DatasetSummary` 字段：`id`、`name`、`version`、`description`、`digest`、`case_count`、`created_at`。相同名称、版本和摘要已经存在时返回已有数据集。

错误码：`41301`、`41501`、`42210`、`42200` 与校验接口相同；并可能返回：

| HTTP | `code` | 场景 |
|---:|---:|---|
| 409 | `40910` | 并发导入触发数据集版本唯一性冲突 |

```bash
curl -sS -X POST "$BASE_URL/api/v1/datasets" \
  -F 'file=@./retail-dataset.zip;type=application/zip'
```

### 4.3 分页查询数据集

- 名称：数据集列表
- 方法与路径：`GET /api/v1/datasets`
- Query 参数：`pageNo`，integer，默认 `1`，最小 `1`；`pageSize`，integer，默认 `20`，范围 1～100
- 请求体：无
- 成功响应：统一响应；`data` 为 `PageData<DatasetSummary>`
- 错误码：`42200`（分页参数无效）、通用 `50000`

```bash
curl -sS "$BASE_URL/api/v1/datasets?pageNo=1&pageSize=20"
```

### 4.4 查询数据集详情

- 名称：数据集详情
- 方法与路径：`GET /api/v1/datasets/{dataset_id}`
- Path 参数：`dataset_id`，数据集 ID
- 请求体：无
- 成功响应：统一响应；`data` 在 `DatasetSummary` 基础上增加 `manifest` 与 `cases`
- 错误码：HTTP `404` / `40410`（数据集不存在）

详情中的 `cases[].images` 是导入后对象存储键，不再是原 ZIP 的相对路径。

```bash
DATASET_ID=替换为数据集ID
curl -sS "$BASE_URL/api/v1/datasets/$DATASET_ID"
```

### 4.5 删除数据集

- 名称：删除未被实验引用的数据集
- 方法与路径：`DELETE /api/v1/datasets/{dataset_id}`
- Path 参数：`dataset_id`，数据集 ID
- 请求体：无
- 成功响应：统一响应，`data` 为 `{"deleted":true}`

错误码：

| HTTP | `code` | 场景 |
|---:|---:|---|
| 404 | `40410` | 数据集不存在 |
| 409 | `40911` | 数据集仍被实验引用 |

```bash
DATASET_ID=替换为数据集ID
curl -sS -X DELETE "$BASE_URL/api/v1/datasets/$DATASET_ID"
```

## 5. 候选预检

### 5.1 静态预检候选与 Schema

- 名称：候选静态预检
- 方法与路径：`POST /api/v1/candidates/preflight`
- Query/Path 参数：无
- 请求体：`candidate` 为 `CandidateSpec`；可选 `schema` 为 JSON Schema 对象
- 成功响应：统一响应；`data` 为 `CandidatePreflightResult`
- 错误码：`42200`（请求模型无效）、通用 `50000`

```json
{
  "candidate": {
    "id": "qwen-vl-openrouter",
    "name": "Qwen VL / fixed provider",
    "adapter": "openrouter",
    "model": "vendor/model-id",
    "api_key_env": "OPENROUTER_API_KEY",
    "provider_order": ["ProviderName"],
    "parameters": {"temperature": 0},
    "structured_output": "native_preferred",
    "data_collection": "deny",
    "disable_cache": true,
    "allow_fallbacks": false,
    "timeout_seconds": 60,
    "concurrency": 2
  },
  "schema": {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "properties": {"category": {"type": "string"}},
    "required": ["category"],
    "additionalProperties": false
  }
}
```

`CandidatePreflightResult` 字段：

- `valid`：是否通过本接口的静态检查。
- `adapter`、`model`：回显候选类型与模型。
- `api_key_configured`：`api_key_env` 未声明或声明的环境变量存在时为 `true`。真实 Adapter 运行仍要求非 Replay 候选配置有效密钥。
- `structured_output_mode`：回显配置策略。
- `unsupported_schema_keywords`：当前静态检查发现的 Provider 风险关键字。
- `warnings`：缺失密钥、未固定 Provider、缓存或回退设置等提示。

当前静态风险关键字为 `$dynamicAnchor`、`$dynamicRef`、`contentEncoding`、`contentMediaType`、`unevaluatedItems`、`unevaluatedProperties`。

该接口不发起付费推理，也不执行完整运行时能力发现；`valid=true` 不等于模型一定可运行。运行时预检对 OpenRouter 还要求 `provider_order` 恰好一个元素。

```bash
curl -sS -X POST "$BASE_URL/api/v1/candidates/preflight" \
  -H 'Content-Type: application/json' \
  --data-binary @candidate-preflight.json
```

## 6. 实验

### 6.1 创建不可变实验配置

- 名称：创建实验
- 方法与路径：`POST /api/v1/experiments`
- 参数：无
- 请求体：`{"spec": ExperimentSpec}`
- 成功响应：统一响应；`data` 为 `ExperimentDetail`

请求示例：

```json
{
  "spec": {
    "schema_version": 1,
    "name": "retail-vlm-selection-v1",
    "dataset_id": "替换为数据集ID",
    "candidates": [
      {
        "id": "openrouter-qwen",
        "name": "Qwen via fixed provider",
        "adapter": "openrouter",
        "model": "vendor/model-id",
        "api_key_env": "OPENROUTER_API_KEY",
        "provider_order": ["ProviderName"],
        "parameters": {"temperature": 0},
        "structured_output": "native_preferred",
        "data_collection": "deny",
        "disable_cache": true,
        "allow_fallbacks": false,
        "timeout_seconds": 60,
        "concurrency": 2
      }
    ],
    "protocol": {
      "repeats_per_case": 3,
      "warmup_requests_per_candidate": 1,
      "concurrency_per_candidate": 2,
      "random_seed": 42
    },
    "decision": {
      "gates": {
        "min_schema_pass_rate": 0.99,
        "min_critical_rule_pass_rate": 1.0,
        "min_coverage": 0.99,
        "max_p95_latency_ms": 3000,
        "max_cost_per_success_usd": 0.02
      },
      "objective": "cost",
      "tie_breakers": ["latency"]
    },
    "human_review": false
  }
}
```

`ExperimentDetail` 字段：`id`、`name`、`dataset_id`、`candidate_count`、`human_review`、`created_at`、`spec`。

错误码：

| HTTP | `code` | 场景 |
|---:|---:|---|
| 404 | `40410` | `dataset_id` 不存在 |
| 422 | `42220` | 候选 `id` 重复 |
| 422 | `42200` | `ExperimentSpec` 字段或取值无效 |

```bash
curl -sS -X POST "$BASE_URL/api/v1/experiments" \
  -H 'Content-Type: application/json' \
  --data-binary @experiment.json
```

### 6.2 查询实验详情

- 名称：实验详情
- 方法与路径：`GET /api/v1/experiments/{experiment_id}`
- Path 参数：`experiment_id`，实验 ID
- 请求体：无
- 成功响应：统一响应；`data` 为 `ExperimentDetail`
- 错误码：HTTP `404` / `40420`（实验不存在）

```bash
EXPERIMENT_ID=替换为实验ID
curl -sS "$BASE_URL/api/v1/experiments/$EXPERIMENT_ID"
```

## 7. 运行与事件

运行状态枚举：`draft`、`queued`、`preflight`、`running`、`waiting_review`、`aggregating`、`completed`、`partial`、`failed`、`cancelled`。

### 7.1 创建运行

- 名称：冻结实验快照并启动后台运行
- 方法与路径：`POST /api/v1/experiments/{experiment_id}/runs`
- Path 参数：`experiment_id`，实验 ID
- 请求体：可选 `idempotency_key`；非空时 1～160 字符。没有幂等键时发送 `{}`
- 成功响应：统一响应；`data` 为 `RunDetail`，`msg` 为 `运行已入队`

`RunDetail` 字段：

- `id`、`experiment_id`、`status`、`cancelled`
- `progress_completed`、`progress_total`、`error_summary`
- `created_at`、`started_at`、`finished_at`
- `snapshot`：创建运行时冻结的实验、数据集、Prompt、Schema、规则和候选配置
- `summary`：运行进度、聚合指标和决策结果；随运行推进而增加字段。聚合完成后包含每个候选/样本的确定性代表结果 `cases`、最多 100 条失败证据 `failures`，以及记录总数与是否截断的 `failure_summary`。启用人审并暂停后持久化 `review_id` 与 `review_status`，页面刷新后仍可进入同一盲评任务

同一实验和相同非空 `idempotency_key` 会返回已有运行，而不是再次入队。

错误码：

| HTTP | `code` | 场景 |
|---:|---:|---|
| 404 | `40420` | 实验不存在 |
| 409 | `40920` | 实验引用的数据集已不存在 |
| 503 | `50320` | 后台任务无法入队；已创建的运行会被标记为 `failed` |
| 422 | `42200` | 请求体无效 |

```bash
EXPERIMENT_ID=替换为实验ID
curl -sS -X POST "$BASE_URL/api/v1/experiments/$EXPERIMENT_ID/runs" \
  -H 'Content-Type: application/json' \
  -d '{"idempotency_key":"retail-2026-08-20-001"}'
```

### 7.2 查询运行状态

- 名称：运行详情
- 方法与路径：`GET /api/v1/runs/{run_id}`
- Path 参数：`run_id`，运行 ID
- 请求体：无
- 成功响应：统一响应；`data` 为 `RunDetail`
- 错误码：HTTP `404` / `40430`（运行不存在）

```bash
RUN_ID=替换为运行ID
curl -sS "$BASE_URL/api/v1/runs/$RUN_ID"
```

### 7.3 读取失败 Attempt 的原始图片

- 名称：读取当前运行中指定 Attempt 的数据集原始图片
- 方法与路径：`GET /api/v1/runs/{run_id}/attempts/{attempt_id}/images/{image_index}`
- Path 参数：`run_id`、`attempt_id`，以及从 0 开始的 `image_index`
- 请求体：无
- 成功响应：原始 `image/png`、`image/jpeg` 或 `image/webp` 字节，不使用 JSON 成功壳；响应包含 `Cache-Control: private, no-store` 和 `X-Content-Type-Options: nosniff`

服务端会同时校验 Attempt 属于当前 Run、DatasetCase 属于运行快照中的 Dataset、对象键位于该数据集前缀下；不能借此端点跨运行枚举 MinIO 对象。

错误码：

| HTTP | `code` | 场景 |
|---:|---:|---|
| 404 | `40430` | 运行不存在 |
| 404 | `40460` | Attempt 不存在或不属于当前运行 |
| 404 | `40461` | 图片序号不存在 |
| 409 | `40960` | 数据库中的图片元数据不可信或不完整 |
| 503 | `50360` | MinIO 图片对象暂时不可用 |
| 422 | `42200` | `image_index` 不是大于等于 0 的整数 |

```bash
RUN_ID=替换为运行ID
ATTEMPT_ID=从运行summary.failures[].attempt_id取得
curl -sS \
  "$BASE_URL/api/v1/runs/$RUN_ID/attempts/$ATTEMPT_ID/images/0" \
  --output failed-case.png
```

### 7.4 请求取消运行

- 名称：取消尚未发出的 Attempt
- 方法与路径：`POST /api/v1/runs/{run_id}/cancel`
- Path 参数：`run_id`，运行 ID
- 请求体：无
- 成功响应：统一响应；`data` 包含 `run_id`、当前 `status`、`cancel_requested`
- 错误码：HTTP `404` / `40430`（运行不存在）

取消只阻止后续外部调用；已经发出的 Provider 请求允许收尾。处于 `waiting_review` 的运行没有在途模型请求，会立即进入 `cancelled`，不要求先完成人审。对终态运行重复调用是幂等查询，不会改写终态。

```bash
RUN_ID=替换为运行ID
curl -sS -X POST "$BASE_URL/api/v1/runs/$RUN_ID/cancel"
```

### 7.5 订阅运行事件

- 名称：SSE 运行事件流
- 方法与路径：`GET /api/v1/runs/{run_id}/events`
- Path 参数：`run_id`，运行 ID
- Header：可选 `Last-Event-ID`；整数序号，小于 0 或无法解析时从 `0` 开始
- 请求体：无
- 成功响应：`text/event-stream`，这是唯一不使用 JSON 统一成功壳的接口
- 错误码：建流前运行不存在时 HTTP `404` / `40430`，响应为统一错误 JSON

每条业务事件由单调递增序号标识：

```text
id: 12
event: attempt.finished
data: {"event_id":"...","run_id":"...","sequence":12,"event_type":"attempt.finished","status":"running","node":"persist_attempt","candidate_id":"balanced","case_id":"shirt-1","progress_completed":4,"progress_total":20,"timestamp":"2026-08-20T00:00:00Z","payload":{"attempt_id":"...","attempt_status":"succeeded"}}

```

没有新事件时服务端发送 `: keepalive` 注释。发现 `completed`、`partial`、`failed` 或 `cancelled` 终态事件后关闭流。断线重连时将最后收到的 `id` 放入 `Last-Event-ID`，服务端会从 PostgreSQL 重放后续事件；Redis 只负责实时唤醒。

```bash
RUN_ID=替换为运行ID
curl -N -sS \
  -H 'Accept: text/event-stream' \
  -H 'Last-Event-ID: 0' \
  "$BASE_URL/api/v1/runs/$RUN_ID/events"
```

## 8. 匿名人工评审

### 8.1 查询盲评任务

- 名称：匿名评审任务详情
- 方法与路径：`GET /api/v1/reviews/{review_id}`
- Path 参数：`review_id`，评审任务 ID，可从 `run.waiting_review` SSE 事件获得
- 请求体：无
- 成功响应：统一响应；`data` 为 `ReviewTask`
- 错误码：HTTP `404` / `40440`（评审任务不存在）

`ReviewTask` 字段：`id`、`review_key`、`status`、`prompt`、`response`、`created_at`、`completed_at`。`prompt.cases[].options[]` 只包含稳定的 `option_id` 与输出，不包含候选身份；有输入图时，case 另含运行范围内的 `image_url`，响应使用 `private, no-store`，其不透明 Attempt ID 不表示候选身份。

```bash
REVIEW_ID=替换为评审任务ID
curl -sS "$BASE_URL/api/v1/reviews/$REVIEW_ID"
```

### 8.2 提交盲评并恢复运行

- 名称：提交人工评审
- 方法与路径：`POST /api/v1/reviews/{review_id}/submit`
- Path 参数：`review_id`，评审任务 ID
- 请求体：`decisions` 数组，1～1000 项
- 成功响应：统一响应；`data` 包含 `run_id`、`accepted`、`resumed`

单项决定字段：

| 字段 | 类型 | 约束 |
|---|---|---|
| `case_id` | string | 1～160 字符，必须属于任务 |
| `winner_option_id` | string | 1～64 字符，必须属于同一 `case_id` |
| `note` | string/null | 最多 1000 字符 |

```json
{
  "decisions": [
    {
      "case_id": "shirt-1",
      "winner_option_id": "a1b2c3d4e5f60708",
      "note": "字段更完整"
    }
  ]
}
```

错误码：

| HTTP | `code` | 场景 |
|---:|---:|---|
| 404 | `40440` | 评审任务不存在 |
| 422 | `42240` | 选项不存在，或选项与 `case_id` 不匹配 |
| 503 | `50320` | 评审已经保存，但恢复任务暂时无法入队 |
| 422 | `42200` | 请求体字段或数量无效 |

任务已完成时再次提交不会覆盖已保存的选择；服务会再次尝试恢复运行，并返回 `accepted=0`。

```bash
REVIEW_ID=替换为评审任务ID
curl -sS -X POST "$BASE_URL/api/v1/reviews/$REVIEW_ID/submit" \
  -H 'Content-Type: application/json' \
  --data-binary @review-decisions.json
```

## 9. 报告

### 9.1 查询或导出报告

- 名称：决策报告详情/导出
- 方法与路径：`GET /api/v1/reports/{run_id}`
- Path 参数：`run_id`，运行 ID
- Query 参数：`format`，可选 `detail`、`json`、`markdown`、`html`、`csv`，默认 `detail`
- 请求体：无
- 成功响应：统一响应；`detail` 返回 `ReportDetail`，其余格式返回 `ReportExport`

`ReportDetail` 字段：`id`、`run_id`、`report_digest`、`decision`、`formats`、`created_at`。`decision.provider_routing` 按候选汇总实际 Provider、Structured Output 模式、缓存状态、fallback 与去重后的 OpenRouter 路由观察；不包含图片、Prompt 或完整模型响应。

`ReportExport` 字段：`format`、`content_type`、`filename`、`content`。当前导出内容放在 JSON 的 `data.content` 中，不是文件流或附件响应。

错误码：

| HTTP | `code` | 场景 |
|---:|---:|---|
| 404 | `40450` | 报告尚未生成 |
| 404 | `40451` | 请求的格式没有对应 artifact |
| 500 | `50051` | 报告索引指向不存在的 artifact |
| 422 | `42200` | `format` 不在允许枚举中 |

```bash
RUN_ID=替换为运行ID

# 查询详情
curl -sS "$BASE_URL/api/v1/reports/$RUN_ID?format=detail"

# 获取 Markdown；正文仍位于 JSON 的 data.content
curl -sS "$BASE_URL/api/v1/reports/$RUN_ID?format=markdown"
```

## 10. Replay Demo

### 10.1 启动无密钥演示

- 名称：Replay Demo
- 方法与路径：`POST /api/v1/demo`
- 参数/请求体：无
- 成功响应：统一响应；`data` 为已入队的 `RunDetail`
- 错误码：HTTP `503` / `50320`（后台任务队列不可用）、通用 `50000`

演示会复用确定性的零售数据集，创建两个 Replay 候选和一个新实验，然后入队运行。它不读取任何模型 API Key。

```bash
curl -sS -X POST "$BASE_URL/api/v1/demo"
```

## 11. 业务错误码索引

| HTTP | `code` | 消息 |
|---:|---:|---|
| 404 | `40410` | 数据集不存在 |
| 404 | `40420` | 实验不存在 |
| 404 | `40430` | 运行不存在 |
| 404 | `40440` | 评审任务不存在 |
| 404 | `40450` | 报告尚未生成 |
| 404 | `40451` | 所需报告格式不存在 |
| 404 | `40460` | Attempt 不存在或不属于当前运行 |
| 404 | `40461` | Attempt 图片序号不存在 |
| 409 | `40910` | 数据集版本已存在 |
| 409 | `40911` | 数据集已被实验引用，不能删除 |
| 409 | `40920` | 实验引用的数据集已不存在 |
| 409 | `40960` | Attempt 图片元数据无效 |
| 413 | `41301` | 上传文件超过大小上限 |
| 415 | `41501` | 数据集必须是 ZIP 文件 |
| 422 | `42210` | 数据集内容或安全校验失败，消息包含具体原因 |
| 422 | `42220` | 候选 id 不允许重复 |
| 422 | `42240` | 评审选项不存在或不属于当前盲评任务 |
| 500 | `50051` | 报告索引损坏 |
| 503 | `50320` | 后台任务队列不可用，或评审已保存但恢复任务无法入队 |
| 503 | `50360` | MinIO 图片对象暂不可用 |

## 12. 最短完整流程

```bash
BASE_URL=http://127.0.0.1:8000

# 1. 无密钥启动 Demo，并从响应 data.id 取得 RUN_ID
curl -sS -X POST "$BASE_URL/api/v1/demo"

# 2. 查询进度
RUN_ID=替换为运行ID
curl -sS "$BASE_URL/api/v1/runs/$RUN_ID"

# 3. 或使用 SSE 等待终态
curl -N -sS "$BASE_URL/api/v1/runs/$RUN_ID/events"

# 4. 查询决策报告
curl -sS "$BASE_URL/api/v1/reports/$RUN_ID?format=detail"
```
