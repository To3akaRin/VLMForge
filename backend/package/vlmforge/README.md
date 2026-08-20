# VLMForge Python Package

该包是 VLMForge 的无状态评测内核，提供稳定的公共类型、数据集预检、确定性评测、
模型能力核验、Pareto 决策、Provider Adapter 和 API 薄客户端。FastAPI 与 LangGraph
服务只负责编排、持久化和恢复，不复制这里的评测算法。

## 稳定入口

- `vlmforge.dataset`：加载 `dataset.yaml` / `cases.jsonl`，验证 Draft 2020-12 Schema，
  阻止路径逃逸和 Zip Slip，并计算原始/规范化图片 SHA-256。
- `vlmforge.evaluation`：严格 JSON 解析、Schema、受限 JSONLogic、字段 F1、重复一致性、
  固定种子 Bootstrap 95% CI 和候选指标汇总。
- `vlmforge.decision`：硬约束过滤、质量/成本/P95 三维 Pareto 和按目标的稳定推荐摘要。
- `vlmforge.providers`：`ProviderAdapter` / `Evaluator` 扩展协议，以及 Replay、OpenRouter、
  OpenAI-compatible Adapter。
- `vlmforge.api_client`：CLI 与 `/api/v1` REST/SSE 的唯一连接层。

## 安全边界

- 业务规则只执行白名单 JSONLogic 运算符，不执行 Python、Shell 或动态导入。
- 数据集路径必须留在根目录内；ZIP 限制文件数、单文件大小、总展开大小并拒绝符号链接。
- 目录上传只打包数据集契约实际引用的文件，不会顺带上传 `.env` 或其他私有文件。
- Provider Key 只通过 `CandidateSpec.api_key_env` 指向环境变量；请求、响应和异常对象不保存 Key。
- 429/503 最多请求三次；网络中断无法确认扣费时抛出 `ProviderUncertainError`，不自动重试。
- OpenRouter 强制单 Provider、`allow_fallbacks=false`、`data_collection=deny`、
  `require_parameters=true`、`X-OpenRouter-Cache=false` 和 Router Metadata。
- 成本缺失始终是 `unknown`，不会作为零成本进入预算推荐。

## CLI

CLI 不实现第二套运行逻辑，所有业务操作都调用 FastAPI：

```bash
uv run --package vlmforge vlmforge validate ./examples/retail-product-demo
uv run --package vlmforge vlmforge run EXPERIMENT_ID --idempotency-key RUN_KEY
uv run --package vlmforge vlmforge status RUN_ID --watch
uv run --package vlmforge vlmforge review REVIEW_ID --winner A
uv run --package vlmforge vlmforge report RUN_ID --format markdown --output report.md
uv run --package vlmforge vlmforge demo
```

服务地址默认是 `http://127.0.0.1:8000`，可通过占位环境变量
`VLMFORGE_API_URL=<YOUR_VLMFORGE_API_URL>` 覆盖。

## 开发验证

该包由仓库根目录的 UV workspace 管理：

```bash
uv sync --all-packages
uv run --package vlmforge pytest backend/package/vlmforge/tests
uv run --package vlmforge ruff check backend/package/vlmforge
uv run --package vlmforge mypy backend/package/vlmforge/src
```

真实付费 Provider 调用不属于默认测试；契约测试使用 `httpx.MockTransport`，Replay 演示无需 Key。
