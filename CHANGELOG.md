# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses semantic versioning.

## [Unreleased]

### Fixed

- 修复数据集 ZIP 解压时 CRC 校验失败被当作服务器内部错误的问题，现返回 HTTP 422 / `42210`，并提示损坏文件名。

## [0.1.0] - 2026-08-20

### Added

- GitHub launch assets, architecture/methodology/deployment documentation, contribution templates, and CI.
- Project-bound synthetic retail product fixture with strict schema, cross-field JSONLogic, and provenance.
- Run-scoped failure evidence with bounded case/failure summaries, isolated original-image retrieval, and richer Markdown/HTML/CSV exports.
- Persistent blind-review IDs in run summaries so a paused LangGraph run remains resumable after a browser refresh.
- A run-scoped LangGraph execution view showing the warm-up barrier, scored fan-out, interrupt/resume stage, gates, and attempt subgraph.
- Draft 2020-12 dataset contract, secure ZIP import, normalized image hashing, and provider schema compatibility preflight.
- Deterministic JSON/schema/rule/field metrics, repeat consistency, bootstrap 95% confidence intervals, cost accounting, hard gates, and Pareto decisions.
- Replay, OpenRouter, and OpenAI-compatible adapters with bounded retry and `uncertain` paid-call recovery semantics.
- LangGraph run/attempt graphs using `Send`, PostgreSQL checkpoints, anonymous-review interrupt/resume, and small checkpoint state.
- FastAPI REST/SSE API, PostgreSQL persistence, ARQ Worker, Redis notification/replay, MinIO artifacts, and report exports.
- Vue 3 decision workbench and no-key Replay Demo.
- Docker Compose topology with API/Worker PostgreSQL `SELECT 1`, Redis write/read/delete, and MinIO put/get/delete readiness gates.

### Changed

- CLI blind-review submission now uses the server contract: `case_id`, opaque `winner_option_id`, and optional `note`.
- Warm-up attempts now finish behind a LangGraph fan-in barrier before the scored matrix is dispatched.
- Frontend package-manager resolution is pinned to pnpm 11.19.0 so Docker builds do not drift with Corepack's latest release.
- `@lucide/vue` is pinned to the reviewed 1.32.0 release so clean builds retain pnpm's minimum-release-age protection.
- Docker frontend installs load the committed pnpm policy and permit build scripts only for `esbuild` and `vue-demi`.
- The run workbench now keeps SSE status and progress monotonic when a reconnect replays older persisted events.
- Real blind-review tasks now include the frozen input image through a run-scoped private endpoint without exposing candidate identity.
- Cancelling a run paused for blind review now reaches the durable `cancelled` terminal state immediately.

### Security

- JSONLogic allowlist with depth/operation limits.
- ZIP Slip, symlink escape, upload size, MIME, image decode, SSRF, and log-redaction boundaries.
- `.env` ignored; committed configuration contains placeholders only.
