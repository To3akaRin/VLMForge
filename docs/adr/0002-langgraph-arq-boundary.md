# ADR-0002：LangGraph 与 ARQ 的职责边界

状态：接受

ARQ 负责把 Run 从 HTTP 生命周期移交给后台 Worker；LangGraph 负责 Run 内部状态机、并行 Attempt、检查点和人工中断。PostgreSQL 保存业务实体与 LangGraph Checkpoint，Redis 只承载队列、实时事件通知和取消信号。

一个 ARQ Job 对应一个 Run，不把每个 Attempt 再发布为独立 ARQ Job。LangGraph `Send` 管理运行矩阵并行，Provider Adapter 自身实施候选级并发限制。
