# VLMForge v0.1 评测方法学

本文档说明当前代码实际执行的评测与决策协议。VLMForge 的目标不是给模型生成一个不透明总分，而是用私有业务图片、结构化输出契约和上线约束，回答“哪个完整候选配置适合当前业务”。

## 1. 适用范围与比较单位

v0.1 面向视觉模型的结构化信息提取。比较单位是“冻结的数据集任务契约 + `CandidateSpec`”，而不是抽象模型名。数据集任务契约固定 Prompt、JSON Schema、业务规则与图片预处理版本；`CandidateSpec` 包括：

- Adapter、模型 ID 与固定 Provider 路由；
- 温度、最大输出、Seed 等 `parameters`；
- `native_only`、`native_preferred` 或 `prompt_only` Structured Output 策略；
- 超时、并发、缓存、数据收集与回退策略；
- 可选的价格覆盖配置。

同一个实验中的候选共享同一份数据集任务契约，以避免把 Prompt/Schema 变化混进模型差异；同一模型经由不同 Provider 或使用不同 Structured Output 策略时应建成不同候选。要比较 Prompt、Schema 或预处理版本，应创建新的数据集版本与独立实验。

当前方法学不评价模型训练能力、通用知识、聊天体验、视频、音频、PDF、RAG 或红队安全，也不声称结果可以推广到数据集之外。

## 2. 数据集契约与完整性

### 2.1 文件契约

一个数据集 ZIP 在根目录或一个一级目录中包含：

- `dataset.yaml`：名称、版本、Prompt/Schema/规则/cases 路径和预处理版本；
- Prompt：非空 UTF-8 文本；
- JSON Schema：顶层为对象，并通过 Draft 2020-12 Schema 自身校验；
- 可选规则文件：顶层为 JSON 数组，每条规则包含唯一 ID、级别、说明和 JSONLogic；
- `cases.jsonl`：每行一个样本，`case_id` 唯一，每个样本含 1～16 张图片；
- PNG、JPEG 或 WebP 图片。

`expected` 可以为空，但当前候选质量分把没有字段标签的正式 Attempt 记为零质量。因此，要使用自动质量推荐，评测集应为每个 case 提供 `expected`；无标签集更适合只看结构、规则、运行指标或人工评审。

### 2.2 路径和资源安全

数据集加载器拒绝：

- 绝对路径、`..`、NUL、反斜杠 ZIP 路径和目录逃逸；
- ZIP 符号链接和重复目标；
- 默认超过 10,000 个成员、单文件超过 32 MiB、解压总量超过 1 GiB；
- 单图超过 40,000,000 像素、无法解码或不受支持的图片格式。

API 上传体积默认上限为 256 MiB，解压总量上限可由服务配置调整。

### 2.3 哈希与去重

每张图片保存两个 SHA-256：

- `raw_sha256`：原始文件字节；
- `normalized_sha256`：应用 EXIF 方向、转换为 RGB/RGBA 后，以固定参数编码成 PNG 的结果。

导入对象存储时按原始 SHA-256 去重；原始哈希相同的图片复用同一对象。数据集 `digest` 由 manifest、Prompt 哈希、Schema、规则、cases，以及每个图片引用的原始/规范化哈希共同生成。任何受评内容变化都会改变摘要。

### 2.4 运行快照

创建运行时，服务冻结并持久化：

- 完整实验配置；
- 数据集 ID、digest、manifest、Prompt、Schema 与规则；
- 完整候选配置。

样本行与图片对象由不可变数据集记录引用，不把图片字节或完整响应塞入 LangGraph State。当前快照没有额外冻结 Provider 模型目录或市场价格；成本依据本次响应用量或候选中的价格覆盖，见第 7 节。

## 3. 默认实验协议

### 3.1 运行矩阵

正式 Attempt 数量为：

```text
正式 Attempt = case 数 × candidate 数 × repeats_per_case
```

另有：

```text
Warm-up Attempt = candidate 数 × warmup_requests_per_candidate
```

默认值为：

- 每个候选 1 次 warm-up；
- 每个 case 与候选组合重复 3 次；
- 随机种子 `42`；
- 候选配置并发 `2`。

Warm-up 按 `case_id` 排序后的样本轮转选择。它会产生真实请求、延迟和费用，但不进入候选质量、覆盖率、延迟或单次成功成本；费用在报告的 `cost_accounting.candidates.<candidate>.warmup` 中单列。Warm-up 失败或状态不确定仍可能使最终运行状态成为 `partial`。

### 3.2 顺序随机化

计划器先生成全部 warm-up 与正式 Attempt，再用 `random_seed` 对全局列表执行确定性 shuffle，并记录 `plan_index`。LangGraph 先把 warm-up 子集作为第一阶段 `Send` 并行执行，等待 fan-in 屏障完成后，才把正式 Attempt 子集作为第二阶段 `Send`。因此 warm-up 一定先于计分请求完成；相同输入与种子会生成相同的阶段内计划顺序。

这属于“固定种子的全局随机化”，当前并不是按位置严格配平的 counterbalancing 或 Latin square。并行调度也意味着实际请求开始顺序可能与 `plan_index` 不完全一致。对强时间漂移的 Provider 做比较时，应分批重复实验并检查时间效应。

### 3.3 并发语义

Worker 对每个候选建立独立信号量，实际外部请求并发读取 `CandidateSpec.concurrency`。创建 `ExperimentSpec` 时会强制每个候选的该值与 `ExperimentProtocol.concurrency_per_candidate` 相同；任何冲突都会在请求校验阶段被拒绝，从而让运行快照只有一个无歧义的并发口径。

## 4. Attempt 执行与状态

每个 Attempt 的执行顺序是：

```text
准备并写入 running/invoking
→ 调用 Provider
→ 严格解析 JSON
→ Draft 2020-12 Schema 校验
→ JSONLogic 规则与字段指标
→ Judge 节点（v0.1 未配置，跳过）
→ 幂等持久化
```

Attempt 状态包括 `planned`、`running`、`succeeded`、`failed`、`uncertain` 和 `cancelled`。

这里的 `succeeded` 表示 Provider 调用、JSON 解析和评测流水线完成，不表示 Schema 或业务规则一定通过。Schema/规则失败保留为确定性评测结果，由硬门禁决定是否淘汰候选。JSON 无法解析时 Attempt 直接成为 `failed`。

运行创建和 Attempt 计划均有持久化唯一标识。恢复时已经终态或已经持久化的 Attempt 会复用，不再次调用 Provider。

## 5. 输出与确定性评测

### 5.1 JSON 解析

模型输出必须是单个 JSON 对象。解析器：

- 接受裸 JSON 对象；
- 接受完整闭合的普通代码围栏或 `json` 代码围栏；
- 拒绝数组、标量、未闭合围栏、非 JSON 围栏和 JSON 后的额外文字；
- 不做截断补全、引号修复或其他启发式“救活”。

这使 JSON 解析率可解释，也避免不同修复器给候选带来额外偏差。

### 5.2 JSON Schema

本地使用 `jsonschema` 的 Draft 2020-12 validator 和 Format Checker。Schema 错误按 JSON 路径排序，最多在单次评测明细中保存前 100 条，并记录总错误数及是否截断。

Provider 原生 Structured Output 的能力可能小于完整 Draft 2020-12。静态候选预检会提示一组高风险关键字；运行时 Adapter 还会发现模型声明的参数和图片能力。此类提示不改变本地 Schema 的最终裁决，本地校验才是确定性事实来源。

Structured Output 策略：

- `native_only`：发送原生 JSON Schema；Provider 拒绝时失败；
- `native_preferred`：先发送原生 Schema，仅当 Provider 以 HTTP 400 明确提到 `response_format`、`json_schema` 或 structured output 时，改用 Prompt 约束再请求一次；
- `prompt_only`：把规范化 Schema 加入 Prompt，不发送原生 `response_format`。

### 5.3 安全 JSONLogic 规则

业务规则由内置白名单解释器执行，不调用 `eval`，也不加载任意 Python。默认最大嵌套深度为 32、最大运算数为 1,000。

当前支持变量、条件、布尔、比较、数组迭代、字符串/数组组合、算术和缺失字段类运算，包括：`var`、`and`、`or`、`if`、`all`、`some`、`none`、`map`、`filter`、`reduce`、比较运算、`!`、`!!`、`in`、`cat`、`merge`、`substr`、`+`、`-`、`*`、`/`、`%`、`min`、`max`、`missing`、`missing_some`。

不支持的运算符、类型错误、除零、深度或运算预算超限都会把该规则判为失败。规则分为：

- `critical`：用于上线硬门禁；
- `warning`：单独报告，不直接覆盖硬门禁或推荐。

若未配置任何 Critical Rule，成功 Attempt 的 Critical Rule 结果按通过处理；失败/不确定 Attempt 按不通过处理。

### 5.4 字段 Exact、Precision、Recall 与 F1

只有 `expected` 非空的 case 才生成字段评测明细。预测值和期望值递归展开成集合：

```text
(JSON Pointer 叶子路径, 规范化 JSON 值)
```

对象键顺序不影响匹配；数组索引属于路径，因此数组顺序会影响匹配；空对象和空数组作为一个叶子值处理。

设：

- `M` 为预测集合与期望集合的交集数量；
- `P` 为预测叶子数量；
- `E` 为期望叶子数量。

则：

```text
Precision = M / P
Recall    = M / E
F1        = 2 × Precision × Recall / (Precision + Recall)
Exact     = 规范化后的整个 JSON 完全相等时为 1，否则为 0
```

当前指标不做大小写、同义词、单位或枚举映射归一化；需要这些业务语义时，应在数据契约中统一，或增加显式 Evaluator。

### 5.5 重复一致性

一致性按“候选 + case”分组，只使用正式、成功且已解析的重复输出。输出先做稳定 JSON 规范化，然后计算：

- `unique_outputs`：不同完整 JSON 的数量；
- `modal_fraction`：众数输出次数 / 成功输出次数；
- `pairwise_agreement`：所有输出对中完全相同的比例。

报告给出各 case 的唯一输出数，以及跨 case 的平均众数比例和平均两两一致率。只有一个成功输出时两两一致率定义为 1；失败输出不进入一致性，所以必须结合 coverage 与错误分布解释，不能单看一致性。

## 6. 聚合指标与 Bootstrap

### 6.1 运行指标

对每个候选，warm-up 以外的全部正式 Attempt 作为分母：

- 请求成功率/coverage：`succeeded / formal_attempts`；
- 无需重试成功率：`succeeded 且 retry_count=0 / formal_attempts`；
- JSON 解析率：存在解析对象的 Attempt 数 / formal attempts；
- Schema 通过率：`succeeded 且 Schema passed / formal_attempts`；
- Critical Rule 通过率：`succeeded 且全部 critical passed / formal_attempts`；
- Warning Rule 通过率：仅配置 Warning Rule 时报告，否则为 `null`；
- 字段 Exact/Precision/Recall/F1：对有标签 case 的正式 Attempt 求算术平均，失败或缺少字段评测的对应项记 0；
- 错误类型分布：按 `error_type`，没有明确类型时按 Attempt 状态计数。

### 6.2 决策质量分

当前 `CandidateMetrics.quality` 定义为正式 Attempt 的字段 F1 均值：

```text
q_i = field_f1，若 Attempt succeeded 且有字段分数
q_i = 0，若 Attempt failed / uncertain / cancelled / 没有 expected

quality = mean(q_i)
```

因此质量分同时惩罚调用失败、解析失败和无标签样本。Schema 与 Critical Rule 的失败不会直接改写一个成功 Attempt 的字段 F1，但会进入各自通过率，并由硬门禁淘汰；人工或未来 Judge 分数也不能覆盖这些门禁。

### 6.3 Bootstrap 95% 置信区间

质量均值使用固定种子的非参数百分位 Bootstrap：

- 输入：上述全部正式 Attempt 的 `q_i`；
- 重采样次数：2,000；
- 置信水平：95%；
- PRNG 种子：42；
- 输出：`quality_ci_low`、`quality_ci_high`。

每次重采样有放回地抽取与原序列相同数量的 Attempt，计算均值；上下界取 Bootstrap 均值分布的 2.5% 和 97.5% 线性插值分位数。固定种子使同一输入产生相同区间。

当前 Bootstrap 以 Attempt 为独立单位，没有按 case 分层，也没有对同一 case 的重复测量做 cluster bootstrap。case 数少、重复数多时，区间可能显得过窄；报告必须同时展示样本规模与数据集构成。

### 6.4 延迟

延迟是非流式 Provider 调用的端到端耗时。P50/P95 仅从正式且成功、延迟非空的 Attempt 计算，使用 `(n-1) × p` 位置上的线性插值分位数。

当前 Adapter 固定 `stream=false`，因此 v0.1 不采集 TTFT。失败或 uncertain 请求不进入 P50/P95，应结合 coverage 一起判断，避免“慢请求失败后被排除”造成幸存者偏差。

## 7. 成本核算

### 7.1 成本来源

成本来源严格标记为：

- `actual`：Provider 响应的 `usage.cost`，或 Replay 记录中的 `usage.cost_usd`；
- `estimated`：Provider 未返回成本，但候选配置了足以计算本次请求的 `pricing_override`；仅按请求/图片计价时不要求 token，用到 token 单价时必须有对应 token 用量；
- `unknown`：上述信息不足。

估算公式为：

```text
prompt_tokens × prompt_per_token_usd
+ completion_tokens × completion_per_token_usd
+ per_request_usd
+ image_count × per_image_usd
```

配置了 `pricing_override` 后，未填写的单价项按 0 参与公式；因此不要提交空的价格覆盖对象，应完整填写业务需要计入的价格项。

### 7.2 单次成功成本

只有所有正式 Attempt 都有已知成本，且至少一次成功时，才计算：

```text
cost_per_success_usd = 全部正式 Attempt 成本总和 / succeeded 数量
```

这会把已知的失败请求成本计入成功产出的实际代价。任一正式 Attempt 成本缺失时，候选成本整体为 `unknown`，不会把缺失值当成 0。若任何已知成本来自覆盖估算，聚合来源标记为 `estimated`，否则为 `actual`。

由于 Provider 错误响应当前通常不保存 usage，发生付费失败时成本很可能变成 `unknown`。这是比低估费用更保守的处理。

### 7.3 成本分账

报告把成本分为：

- `candidate_inference`：正式候选请求；
- `warmup`：warm-up 请求；
- `judge`：v0.1 未配置，固定报告 `not_configured` 和 0 次请求。

Warm-up 和 Judge 不进入候选的 `cost_per_success_usd`。成本来源为 `unknown` 时，设置了预算硬约束的候选会被淘汰。

## 8. 硬门禁

用户可以分别声明：

- 最低 Schema 通过率；
- 最低 Critical Rule 通过率；
- 最低 coverage；
- 最大 P95 延迟；
- 最大单次成功成本。

门禁按点估计值逐项执行。低于最低值或高于最大值时，候选 `eligible=false`，并保存稳定、可读的 `rejection_reasons`，例如：

```text
schema_pass_rate<0.990000(actual=0.950000)
p95_latency_ms>3000.000000(actual=3450.000000)
cost_unknown
```

若声明延迟或成本上限，而相应指标未知，也直接失败。当前门禁不使用置信区间上下界；质量置信区间仅用于展示不确定性。

## 9. 三维 Pareto 前沿

只有通过全部硬门禁，并且 P95 与单次成功成本都非空的候选，才进入 Pareto 计算。三个方向是：

- 质量越高越好；
- P95 越低越好；
- 单次成功成本越低越好。

若候选 A 在三维上都不差于 B，且至少一维严格优于 B，则 A 支配 B。没有被其他合格候选支配的集合标记为 `pareto=true`。

即使用户没有设置成本门禁，成本未知的候选也不具备完整三维坐标，当前版本不会进入 Pareto 或自动推荐。这种候选仍保留在报告中；当前 `rejection_reasons` 只记录硬门禁失败，不会为三维坐标缺失追加原因，应结合 `null` 指标和 `pareto=false` 解读。

## 10. 推荐与稳定摘要

实验必须显式选择主目标：

- `cost`：单次成功成本最小；
- `latency`：P95 最小；
- `quality`：质量最大。

推荐池只包含合格且位于 Pareto 前沿的候选。系统先按主目标排序，再依次使用用户声明的 `tie_breakers`；仍相同时按 `candidate_id` 字典序稳定决胜。没有可比较候选时，`recommended_candidate_id=null`，不会强行给出赢家。

`report_digest` 是以下稳定载荷的 SHA-256：

- `run_id`；
- 按 `candidate_id` 排序的候选决策指标、门禁和 Pareto 标记；
- 推荐候选与推荐理由。

生成时间不进入摘要。运行指标、成本分账与人工盲评统计是在决策载荷外追加的，也不进入当前摘要。因此同一 `run_id` 与同一决策输入可重复得到相同 digest；不同运行 ID 即使指标相同，digest 也不同。

## 11. 匿名人工盲评

启用 `human_review` 后，自动聚合完成时为每个 case 选取各候选最小 `repeat_index` 的成功输出。候选身份被替换为由 `run_id + case_id + candidate_id` 生成的稳定 option ID，选项顺序也用稳定哈希排序。评审同时显示同一冻结 case 的输入图；图片 URL 受 `run_id + attempt_id` 范围校验、使用不透明 ID 且不携带候选名称。

LangGraph 在 `interrupt()` 暂停。提交评审后保存决定，再用 `Command(resume=...)` 恢复。刷新页面或重复提交不会覆盖已经完成的评审。

当前报告只汇总每个候选的人工获胜次数，并明确 `does_not_override_hard_gates=true`。人工结果不会改变 Pareto、自动推荐或 report digest。若某 case 少于两个可比较的成功候选输出，则不生成该 case 的盲评项；所有 case 都不足时跳过评审。

## 12. 重试、`uncertain` 与付费语义

VLMForge 不承诺付费请求 exactly-once。Worker 在调用前先把 Attempt 提交为 `invoking`：

- 若恢复时发现 Attempt 停在 `invoking`，说明请求可能已发出，直接标记 `uncertain`，不自动补发；
- `httpx` 网络错误或超时无法证明 Provider 是否执行，也直接标记 `uncertain`；
- HTTP 429/503 是明确响应，按 `Retry-After` 重试，等待上限 30 秒，每个调用阶段最多 3 次请求；
- 其他 HTTP 错误标记 `failed`；
- `native_preferred` 遇到明确的原生 Schema 400 拒绝时会开始一次 Prompt fallback 调用阶段，该阶段有自己的 429/503 重试预算。

`uncertain` 在质量、Schema、Critical 与 coverage 聚合中按未成功处理，成本通常为 `unknown`。只要任何 Attempt 为 `failed` 或 `uncertain`，报告仍可生成，但运行终态为 `partial`。

取消运行只设置取消标记并阻止后续尚未调用的 Attempt；已经发出的请求允许完成。取消不扩大为撤销 Provider 账单。

## 13. OpenRouter 固定性

OpenRouter 运行时预检要求：

- `provider_order` 恰好一个 Provider；
- `allow_fallbacks=false`；
- `disable_cache=true`；
- `data_collection=deny`；
- 声明的模型参数和图片能力可被发现或明确核验。

实际请求固定发送 `allow_fallbacks=false`、`require_parameters=true`、`data_collection=deny`，并请求禁用缓存、开启 Router Metadata。图片以 Base64 data URL 发送，不需要公开 URL。Workflow 持久化实际 Provider 名称、请求 ID、延迟、重试次数、用量摘要与 Structured Output 模式；Adapter 元数据随原始响应 artifact 保存。报告中的 `provider_routing` 按候选汇总实际 Provider、结构化输出模式、缓存状态、Prompt fallback 和去重后的 OpenRouter 路由观察，不复制完整响应。完整模型响应保存在对象存储中，不进入 SSE 或普通日志；Prompt 与图片也不进入 SSE 或普通日志。

## 14. 可复现性边界与已知局限

VLMForge 能固定数据、配置、运行计划和确定性评分，但不能消除外部模型漂移。阅读报告时应注意：

1. 云端模型权重、Provider 基础设施、排队和计价可能在两次运行之间变化；当前快照没有冻结 Provider 目录或市场价格表。
2. warm-up 与正式请求分阶段执行；正式阶段内部是固定种子的全局 shuffle，不是严格的平衡随机化，并发会进一步改变真实开始顺序。
3. 非流式调用不提供 TTFT；P95 只覆盖成功请求。
4. Bootstrap 把 Attempt 当作独立样本，没有按 case 聚类或分层，也没有为 Schema/规则率生成区间。
5. 自动质量只使用字段 F1；无 `expected` 的 Attempt 记 0。v0.1 的 Judge 节点未配置，不会产生语义分数。
6. 字段比较是严格路径和值匹配，不自动处理同义词、大小写、单位或容差。
7. 一致性只看成功输出；高一致性必须结合 coverage 解读。
8. 失败响应通常没有可核算 usage，因此成本可能保守地变为 `unknown`。
9. 人工盲评当前只作为补充统计，不参与推荐。
10. 小数据集、类别失衡、标签错误和业务分布漂移都会直接限制结论的外推性。

推荐在正式选型前：检查数据版权和标签质量；按关键业务切片查看错误；确保所有用于质量推荐的 case 都有 `expected`；对候选做多时段重复运行；把 Schema、Critical Rule、coverage、P95 和预算设置为明确硬门禁，而不是仅比较平均 F1。
