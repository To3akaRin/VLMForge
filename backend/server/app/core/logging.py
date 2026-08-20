"""Loguru 唯一配置入口。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from loguru import logger as _logger

from app.config.settings import Settings
from app.core.context import request_id_ctx_var


def _inject_request_id(record: dict[str, Any]) -> None:
    record["extra"]["request_id"] = request_id_ctx_var.get()


logger = _logger.patch(_inject_request_id)  # type: ignore[arg-type]


def configure_logging(settings: Settings) -> None:
    """幂等配置日志 sink，业务模块只能导入本模块的 logger。"""

    logger.remove()
    log_format = (
        "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
        "<level>{level: <8}</level> | request_id - {extra[request_id]} | "
        "{name}:{function}:{line} | <level>{message}</level>"
    )
    if settings.log_console_enabled:
        logger.add(
            sys.stdout,
            level=settings.log_console_level,
            format=log_format,
            enqueue=True,
        )
    if settings.log_file_enabled:
        path = Path(settings.log_file_path)
        path.mkdir(parents=True, exist_ok=True)
        logger.add(
            path / "app.log",
            level=settings.log_file_level,
            format=log_format,
            rotation=settings.log_rotation,
            retention=settings.log_retention,
            encoding="utf-8",
            enqueue=True,
        )
