from __future__ import annotations

import zipfile
from pathlib import Path

import httpx
from PIL import Image

from vlmforge.api_client import (
    DATASET_VALIDATE_PATH,
    DEMO_PATH,
    EXPERIMENT_RUN_PATH,
    REPORT_PATH,
    REVIEW_SUBMIT_PATH,
    RUN_EVENTS_PATH,
    RUN_STATUS_PATH,
    VLMForgeApiClient,
    parse_sse_lines,
)


def test_cli_paths_are_stable_server_contract() -> None:
    assert DATASET_VALIDATE_PATH == "/api/v1/datasets/validate"
    assert EXPERIMENT_RUN_PATH == "/api/v1/experiments/{experiment_id}/runs"
    assert RUN_STATUS_PATH == "/api/v1/runs/{run_id}"
    assert RUN_EVENTS_PATH == "/api/v1/runs/{run_id}/events"
    assert REVIEW_SUBMIT_PATH == "/api/v1/reviews/{review_id}/submit"
    assert REPORT_PATH == "/api/v1/reports/{run_id}"
    assert DEMO_PATH == "/api/v1/demo"


def test_api_client_is_thin_and_uploads_dataset_as_multipart_zip(tmp_path: Path) -> None:
    captured: dict[str, object] = {}
    dataset = tmp_path / "dataset"
    (dataset / "images").mkdir(parents=True)
    Image.new("RGB", (1, 1), "blue").save(dataset / "images/item.png")
    (dataset / "prompt.txt").write_text("提取", encoding="utf-8")
    (dataset / "schema.json").write_text('{"type":"object"}', encoding="utf-8")
    (dataset / "cases.jsonl").write_text(
        '{"case_id":"1","images":["images/item.png"]}\n', encoding="utf-8"
    )
    (dataset / "dataset.yaml").write_text(
        """schema_version: 1
name: demo
version: '1'
prompt_path: prompt.txt
schema_path: schema.json
cases_path: cases.jsonl
""",
        encoding="utf-8",
    )
    (dataset / ".env").write_text("SHOULD_NOT_BE_UPLOADED=1", encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["content_type"] = request.headers["Content-Type"]
        captured["body"] = request.content
        return httpx.Response(200, json={"status": True})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        result = VLMForgeApiClient(
            base_url="http://vlmforge.test", client=http_client
        ).validate_dataset(str(dataset))

    assert result == {"status": True}
    assert captured["method"] == "POST"
    assert captured["path"] == "/api/v1/datasets/validate"
    assert str(captured["content_type"]).startswith("multipart/form-data;")
    body = captured["body"]
    assert isinstance(body, bytes)
    assert b'dataset.yaml' in body
    assert b"SHOULD_NOT_BE_UPLOADED" not in body


def test_api_client_accepts_existing_zip(tmp_path: Path) -> None:
    archive = tmp_path / "dataset.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("dataset.yaml", "name: demo")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": True})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        result = VLMForgeApiClient(
            base_url="http://vlmforge.test", client=http_client
        ).validate_dataset(str(archive))

    assert result == {"status": True}


def test_report_unwraps_export_envelope() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "format": "markdown",
                    "content_type": "text/markdown; charset=utf-8",
                    "filename": "report.md",
                    "content": "# Report",
                }
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        response = VLMForgeApiClient(
            base_url="http://vlmforge.test", client=http_client
        ).report("run-1", "markdown")

    assert response.text == "# Report"


def test_review_submission_matches_server_schema() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = request.content
        return httpx.Response(200, json={"status": True, "data": {"resumed": True}})

    payload = {
        "decisions": [
            {
                "case_id": "case-1",
                "winner_option_id": "option-a1",
                "note": "更准确",
            }
        ]
    }
    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        result = VLMForgeApiClient(
            base_url="http://vlmforge.test", client=http_client
        ).submit_review("review-1", payload)

    assert result["data"]["resumed"] is True
    body = captured["body"]
    assert isinstance(body, bytes)
    assert b'"case_id":"case-1"' in body
    assert b'"winner_option_id":"option-a1"' in body


def test_parse_sse_supports_id_event_and_multiline_data() -> None:
    messages = list(
        parse_sse_lines(
            iter(
                [
                    "id: 12",
                    "event: progress",
                    'data: {"first":',
                    'data: "second"}',
                    "",
                ]
            )
        )
    )

    assert messages[0].event_id == "12"
    assert messages[0].event == "progress"
    assert messages[0].data == '{"first":\n"second"}'
