from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

import vlmforge.cli as cli_module
from vlmforge.api_client import SseMessage


class FakeClient:
    def validate_dataset(self, dataset_path: str) -> dict[str, Any]:
        return {"operation": "validate", "dataset_path": dataset_path}

    def run_experiment(
        self, experiment_id: str, *, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return {
            "operation": "run",
            "experiment_id": experiment_id,
            "idempotency_key": idempotency_key,
        }

    def run_status(self, run_id: str) -> dict[str, Any]:
        return {"operation": "status", "run_id": run_id}

    def stream_events(
        self, run_id: str, *, last_event_id: str | None = None
    ) -> Iterator[SseMessage]:
        yield SseMessage(
            event="progress",
            event_id="2",
            data=json.dumps({"run_id": run_id, "last": last_event_id}),
        )

    def submit_review(self, review_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {"review_id": review_id, **payload}

    def report(self, run_id: str, report_format: str) -> httpx.Response:
        return httpx.Response(200, content=f"{run_id}:{report_format}".encode())

    def demo(self, *, action: str = "run") -> dict[str, Any]:
        return {"operation": "demo", "action": action}


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    monkeypatch.setattr(cli_module, "_client", lambda api_url: FakeClient())
    return CliRunner()


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["init"], '"action": "init"'),
        (["validate", "/datasets/demo"], '"dataset_path": "/datasets/demo"'),
        (["run", "experiment-1"], '"experiment_id": "experiment-1"'),
        (["status", "run-1"], '"run_id": "run-1"'),
        (["demo"], '"action": "run"'),
    ],
)
def test_cli_commands_are_api_thin_clients(
    runner: CliRunner, arguments: list[str], expected: str
) -> None:
    result = runner.invoke(cli_module.app, arguments)

    assert result.exit_code == 0
    assert expected in result.stdout


def test_cli_status_watch_and_review(runner: CliRunner) -> None:
    watched = runner.invoke(
        cli_module.app,
        ["status", "run-1", "--watch", "--last-event-id", "1"],
    )
    reviewed = runner.invoke(
        cli_module.app,
        [
            "review",
            "review-1",
            "--case-id",
            "case-1",
            "--winner-option",
            "option-a1",
            "--note",
            "更准确",
        ],
    )

    assert watched.exit_code == 0
    assert '"last": "1"' in watched.stdout
    assert reviewed.exit_code == 0
    assert '"case_id": "case-1"' in reviewed.stdout
    assert '"winner_option_id": "option-a1"' in reviewed.stdout


def test_cli_report_can_write_file(runner: CliRunner, tmp_path: Path) -> None:
    output = tmp_path / "report.md"

    result = runner.invoke(
        cli_module.app,
        ["report", "run-1", "--format", "markdown", "--output", str(output)],
    )

    assert result.exit_code == 0
    assert output.read_text(encoding="utf-8") == "run-1:markdown"


def test_cli_rejects_invalid_review_and_report_options(runner: CliRunner) -> None:
    review = runner.invoke(
        cli_module.app,
        ["review", "review-1", "--case-id", "case-1"],
    )
    report = runner.invoke(cli_module.app, ["report", "run-1", "--format", "pdf"])

    assert review.exit_code != 0
    assert report.exit_code != 0
