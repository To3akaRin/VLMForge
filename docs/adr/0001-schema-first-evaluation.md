# ADR-0001：Schema-first 业务评测

状态：接受

VLMForge 使用 JSON Schema Draft 2020-12 做本地结构校验，使用安全 JSONLogic 表达跨字段业务规则。LLM Judge 与人工盲评仅作为可选补充，不得覆盖确定性失败。这样可以复现“输出是否可直接进入生产链路”，而不是只判断回答看起来是否合理。
