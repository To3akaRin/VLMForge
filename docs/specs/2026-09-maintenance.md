# 2026 年 9 月小更新：损坏 ZIP 错误处理

2026-09-09 用户要求“随便搞个小更新”，本次范围收窄为 ZIP 成员 CRC 损坏的错误处理。

## 范围与验收

- 问题：ZIP 目录可读但成员 CRC 损坏时，safe_extract_zip 抛出未处理的 BadZipFile，数据集校验接口返回 HTTP 500。
- 修复：解压阶段仅将 BadZipFile 转为 DatasetError，复用现有服务层映射，返回 HTTP 422 / 42210，消息指出损坏成员；磁盘和权限等系统错误保持原语义。
- 验收：真实 CRC 损坏夹具触发包级错误；通过 ASGI 请求验证接口的状态码、错误码和消息；正常 ZIP 测试与后端回归保持通过。
- 不改 Compose、评测算法、公共类型、依赖或前端；不接入 EvalPort，不调用付费模型。
- 同步 API.md、CHANGELOG.md；启动、配置和部署方式未变，README 无需调整。

## 实施与验证

- 已先添加回归测试，确认修复前包级抛出 BadZipFile、API 返回 500。
- 最小修复后执行 uv run pytest、uv run ruff check backend、uv run mypy --strict backend、uv build --package vlmforge 和 git diff --check。
- 验证结果：107 项 Python 测试全部通过；Ruff 通过；109 个源文件严格类型检查通过；wheel/sdist 构建成功；git diff --check 通过。
- 状态：实现及本地验证完成。此更新不涉及容器或前端，不重复运行相应验收；GitHub 推送不代表 Release 或部署上线。
