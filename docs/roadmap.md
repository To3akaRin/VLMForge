# Roadmap

Roadmap 表示方向，不是交付承诺。v0.1 的首要目标是让私有图片 + Structured Output 的选型决定可复现、可解释。

## v0.1.0 — Local decision workbench

- [x] Draft 2020-12 数据集契约、图片双 SHA-256、ZIP 安全导入。
- [x] Schema、JSONLogic、字段 F1、一致性、Bootstrap CI。
- [x] Replay、OpenRouter、OpenAI-compatible Adapter。
- [x] LangGraph `Send`、PostgreSQL Checkpoint、Interrupt/Resume。
- [x] ARQ、SSE 重放、报告导出、Docker Compose。
- [x] Vue 决策面板、失败证据与匿名盲评。
- [x] 无 Key Replay Demo 与合成零售示例。

## v0.2 — Reproducibility and CI ergonomics

- [ ] 版本化评测快照导入/导出和差异视图。
- [ ] GitHub Actions 注释与硬门禁退出码。
- [ ] 更丰富的多图 case 与字段级错误聚类。
- [ ] Provider 定价快照审批与变更提示。
- [ ] Replay 录制脱敏工具和夹具校验器。

## v0.3 — Team review without SaaS

- [ ] 仍保持自托管前提下的多个本地评审者与一致性统计。
- [ ] Rubric 模板、抽样策略和评审队列筛选。
- [ ] 运行对比与决策审计时间线。

## 长期候选方向

- 社区 Adapter SDK 与契约测试套件。
- 可插拔确定性 Evaluator。
- 数据集切片、漂移检测和置信度预算。
- 与 Langfuse/Phoenix 等可观测工具进行可选导出集成。

## 持续不做

公共排行榜、模型训练/微调、GPU 调度、模型托管、视频/音频/PDF/RAG、Agent 聊天、红队与自动 Prompt 优化不在当前产品边界内。任何边界变更必须先写规格与 ADR。
