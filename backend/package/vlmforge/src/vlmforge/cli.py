"""VLMForge API 的命令行薄客户端。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import typer

from vlmforge.api_client import ApiClientError, VLMForgeApiClient

app = typer.Typer(
    name="vlmforge",
    help="用私有图片、JSON Schema 和业务约束选择视觉模型。",
    no_args_is_help=True,
)


def _client(api_url: str | None) -> VLMForgeApiClient:
    return VLMForgeApiClient(base_url=api_url)


def _print_json(value: Any) -> None:
    typer.echo(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def _handle_error(exc: ApiClientError) -> None:
    typer.echo(f"错误：{exc}", err=True)
    raise typer.Exit(code=1) from exc


ApiUrl = Annotated[
    str | None,
    typer.Option("--api-url", envvar="VLMFORGE_API_URL", help="VLMForge API 根地址"),
]


@app.command("init")
def init_demo(api_url: ApiUrl = None) -> None:
    """通过服务端初始化 Replay 演示，不在 CLI 复制业务逻辑。"""

    try:
        _print_json(_client(api_url).demo(action="init"))
    except ApiClientError as exc:
        _handle_error(exc)


@app.command()
def validate(
    dataset_path: Annotated[str, typer.Argument(help="服务端可访问的数据集目录")],
    api_url: ApiUrl = None,
) -> None:
    """请求 API 验证数据集。"""

    try:
        _print_json(_client(api_url).validate_dataset(dataset_path))
    except ApiClientError as exc:
        _handle_error(exc)


@app.command()
def run(
    experiment_id: Annotated[str, typer.Argument(help="实验 ID")],
    idempotency_key: Annotated[
        str | None, typer.Option("--idempotency-key", help="安全重试用幂等键")
    ] = None,
    api_url: ApiUrl = None,
) -> None:
    """创建实验运行。"""

    try:
        _print_json(
            _client(api_url).run_experiment(
                experiment_id, idempotency_key=idempotency_key
            )
        )
    except ApiClientError as exc:
        _handle_error(exc)


@app.command()
def status(
    run_id: Annotated[str, typer.Argument(help="运行 ID")],
    watch: Annotated[bool, typer.Option("--watch", help="通过 SSE 持续输出事件")] = False,
    last_event_id: Annotated[
        str | None, typer.Option("--last-event-id", help="从指定 SSE 事件后恢复")
    ] = None,
    api_url: ApiUrl = None,
) -> None:
    """查询运行状态，或持续观察 SSE。"""

    client = _client(api_url)
    try:
        if watch:
            for message in client.stream_events(run_id, last_event_id=last_event_id):
                _print_json(message.json())
        else:
            _print_json(client.run_status(run_id))
    except (ApiClientError, json.JSONDecodeError) as exc:
        _handle_error(
            exc if isinstance(exc, ApiClientError) else ApiClientError("SSE data 不是 JSON")
        )


@app.command()
def review(
    review_id: Annotated[str, typer.Argument(help="评审任务 ID")],
    case_id: Annotated[str, typer.Option("--case-id", help="盲评任务中的样本 ID")],
    winner_option_id: Annotated[
        str,
        typer.Option(
            "--winner-option",
            help="服务端返回的不透明选项 ID；不得填写模型名",
        ),
    ],
    note: Annotated[str | None, typer.Option("--note", help="可选评审说明")] = None,
    api_url: ApiUrl = None,
) -> None:
    """提交匿名盲评并恢复 LangGraph。"""

    decision: dict[str, Any] = {
        "case_id": case_id,
        "winner_option_id": winner_option_id,
    }
    if note:
        decision["note"] = note
    payload: dict[str, Any] = {"decisions": [decision]}
    try:
        _print_json(_client(api_url).submit_review(review_id, payload))
    except ApiClientError as exc:
        _handle_error(exc)


@app.command()
def report(
    run_id: Annotated[str, typer.Argument(help="运行 ID")],
    report_format: Annotated[
        str, typer.Option("--format", help="html、markdown、json 或 csv")
    ] = "json",
    output: Annotated[
        Path | None, typer.Option("--output", help="输出文件；省略则写 stdout")
    ] = None,
    api_url: ApiUrl = None,
) -> None:
    """下载运行报告。"""

    if report_format not in {"html", "markdown", "json", "csv"}:
        raise typer.BadParameter("format 必须是 html、markdown、json 或 csv")
    try:
        response = _client(api_url).report(run_id, report_format)
        if output is None:
            typer.echo(response.text)
        else:
            output.write_bytes(response.content)
            typer.echo(str(output))
    except (ApiClientError, OSError) as exc:
        _handle_error(
            exc if isinstance(exc, ApiClientError) else ApiClientError(f"无法写入报告: {output}")
        )


@app.command()
def demo(api_url: ApiUrl = None) -> None:
    """启动无需 API Key 的 Replay Demo。"""

    try:
        _print_json(_client(api_url).demo(action="run"))
    except ApiClientError as exc:
        _handle_error(exc)


if __name__ == "__main__":
    app()
