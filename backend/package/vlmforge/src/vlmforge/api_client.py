"""CLI 使用的轻量 REST/SSE 客户端，所有业务逻辑保留在服务端。"""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from vlmforge.dataset import DatasetError, load_dataset

DATASET_VALIDATE_PATH = "/api/v1/datasets/validate"
EXPERIMENT_RUN_PATH = "/api/v1/experiments/{experiment_id}/runs"
RUN_STATUS_PATH = "/api/v1/runs/{run_id}"
RUN_EVENTS_PATH = "/api/v1/runs/{run_id}/events"
REVIEW_SUBMIT_PATH = "/api/v1/reviews/{review_id}/submit"
REPORT_PATH = "/api/v1/reports/{run_id}"
DEMO_PATH = "/api/v1/demo"


class ApiClientError(RuntimeError):
    """服务不可达或返回非成功响应。"""


@dataclass(frozen=True, slots=True)
class SseMessage:
    event: str | None
    event_id: str | None
    data: str

    def json(self) -> Any:
        return json.loads(self.data)


def parse_sse_lines(lines: Iterator[str]) -> Iterator[SseMessage]:
    """按 SSE 空行边界解析事件，支持多行 data。"""

    event: str | None = None
    event_id: str | None = None
    data: list[str] = []
    for line in lines:
        line = line.rstrip("\r\n")
        if not line:
            if data:
                yield SseMessage(event=event, event_id=event_id, data="\n".join(data))
            event = None
            event_id = None
            data = []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if field == "event":
            event = value
        elif field == "id":
            event_id = value
        elif field == "data":
            data.append(value)
    if data:
        yield SseMessage(event=event, event_id=event_id, data="\n".join(data))


class VLMForgeApiClient:
    """VLMForge REST API 薄客户端。"""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout_seconds: float = 30,
        client: httpx.Client | None = None,
    ) -> None:
        resolved_url = base_url or os.environ.get("VLMFORGE_API_URL") or "http://127.0.0.1:8000"
        self.base_url = resolved_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._client = client

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        files: Any = None,
    ) -> httpx.Response:
        client, owned = self._client or httpx.Client(), self._client is None
        try:
            response = client.request(
                method,
                f"{self.base_url}{path}",
                json=json_body,
                params=params,
                files=files,
                timeout=self.timeout_seconds,
            )
        except httpx.RequestError as exc:
            raise ApiClientError(f"无法连接 VLMForge API: {self.base_url}") from exc
        finally:
            if owned:
                client.close()
        if response.status_code >= 400:
            request_id = response.headers.get("X-Request-ID")
            suffix = f", request_id={request_id}" if request_id else ""
            raise ApiClientError(f"VLMForge API 返回 HTTP {response.status_code}{suffix}")
        return response

    def validate_dataset(self, dataset_path: str) -> Any:
        source = Path(dataset_path)
        if not source.exists():
            raise ApiClientError(f"数据集路径不存在: {source}")
        with tempfile.TemporaryDirectory(prefix="vlmforge-cli-") as temporary:
            if source.is_dir():
                try:
                    bundle = load_dataset(source)
                except DatasetError as exc:
                    raise ApiClientError(f"本地数据集预检失败: {exc}") from exc
                archive = Path(temporary) / "dataset.zip"
                included = {
                    "dataset.yaml",
                    bundle.manifest.prompt_path,
                    bundle.manifest.schema_path,
                    bundle.manifest.cases_path,
                    *(asset.relative_path for asset in bundle.assets),
                }
                if bundle.manifest.rules_path is not None:
                    included.add(bundle.manifest.rules_path)
                with zipfile.ZipFile(
                    archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
                ) as handle:
                    for relative_path in sorted(included):
                        path = bundle.root / relative_path
                        handle.write(path, Path(relative_path).as_posix())
            elif source.is_file() and zipfile.is_zipfile(source):
                archive = source
            else:
                raise ApiClientError("validate 只接受数据集目录或 ZIP 文件")
            with archive.open("rb") as upload:
                return self._request(
                    "POST",
                    DATASET_VALIDATE_PATH,
                    files={"file": (archive.name, upload, "application/zip")},
                ).json()

    def run_experiment(self, experiment_id: str, *, idempotency_key: str | None = None) -> Any:
        path = EXPERIMENT_RUN_PATH.format(experiment_id=experiment_id)
        body = {"idempotency_key": idempotency_key} if idempotency_key else {}
        return self._request("POST", path, json_body=body).json()

    def run_status(self, run_id: str) -> Any:
        return self._request("GET", RUN_STATUS_PATH.format(run_id=run_id)).json()

    def submit_review(self, review_id: str, payload: dict[str, Any]) -> Any:
        return self._request(
            "POST", REVIEW_SUBMIT_PATH.format(review_id=review_id), json_body=payload
        ).json()

    def report(self, run_id: str, report_format: str) -> httpx.Response:
        response = self._request(
            "GET", REPORT_PATH.format(run_id=run_id), params={"format": report_format}
        )
        try:
            payload = response.json()
            data = payload["data"]
            content = data["content"]
            content_type = data["content_type"]
            filename = data["filename"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ApiClientError("报告导出响应缺少 content") from exc
        if not all(isinstance(value, str) for value in (content, content_type, filename)):
            raise ApiClientError("报告导出响应字段类型无效")
        return httpx.Response(
            200,
            content=content.encode("utf-8"),
            headers={
                "Content-Type": content_type,
                "Content-Disposition": f'attachment; filename="{filename}"',
            },
        )

    def demo(self, *, action: str = "run") -> Any:
        # v0.1 的 init 与 demo 都复用同一 Replay Demo API；action 仅用于 CLI 语义。
        if action not in {"init", "run"}:
            raise ValueError("demo action 只允许 init 或 run")
        return self._request("POST", DEMO_PATH).json()

    def stream_events(
        self, run_id: str, *, last_event_id: str | None = None
    ) -> Iterator[SseMessage]:
        headers = {"Accept": "text/event-stream"}
        if last_event_id:
            headers["Last-Event-ID"] = last_event_id
        client, owned = self._client or httpx.Client(), self._client is None
        try:
            with client.stream(
                "GET",
                f"{self.base_url}{RUN_EVENTS_PATH.format(run_id=run_id)}",
                headers=headers,
                timeout=None,
            ) as response:
                if response.status_code >= 400:
                    raise ApiClientError(
                        f"VLMForge SSE 返回 HTTP {response.status_code}"
                    )
                yield from parse_sse_lines(response.iter_lines())
        except httpx.RequestError as exc:
            raise ApiClientError("VLMForge SSE 连接中断") from exc
        finally:
            if owned:
                client.close()


__all__ = [
    "ApiClientError",
    "DATASET_VALIDATE_PATH",
    "DEMO_PATH",
    "EXPERIMENT_RUN_PATH",
    "REPORT_PATH",
    "REVIEW_SUBMIT_PATH",
    "RUN_EVENTS_PATH",
    "RUN_STATUS_PATH",
    "SseMessage",
    "VLMForgeApiClient",
    "parse_sse_lines",
]
