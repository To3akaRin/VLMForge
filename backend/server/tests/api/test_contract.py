from __future__ import annotations

import httpx
import pytest

from app.config.settings import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_health_response_and_request_id_contract() -> None:
    app = create_app(
        Settings(log_file_enabled=False, startup_dependency_checks=False),
        run_startup_checks=False,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health/live", headers={"X-Request-ID": "test-request"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test-request"
    assert response.json() == {
        "code": 200,
        "status": True,
        "msg": "success",
        "data": {"status": "alive"},
    }


@pytest.mark.asyncio
async def test_validation_errors_use_stable_envelope() -> None:
    app = create_app(
        Settings(log_file_enabled=False, startup_dependency_checks=False),
        run_startup_checks=False,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/v1/candidates/preflight", json={})

    payload = response.json()
    assert response.status_code == 422
    assert payload["code"] == 42200
    assert payload["status"] is False
    assert payload["msg"] == "请求参数校验失败"
    assert payload["data"]["request_id"]


@pytest.mark.asyncio
async def test_not_found_uses_stable_envelope() -> None:
    app = create_app(
        Settings(log_file_enabled=False, startup_dependency_checks=False),
        run_startup_checks=False,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/missing")

    assert response.status_code == 404
    assert response.json()["code"] == 40400
    assert response.json()["status"] is False


def test_openapi_contains_v01_contract() -> None:
    app = create_app(
        Settings(log_file_enabled=False, startup_dependency_checks=False),
        run_startup_checks=False,
    )
    paths = app.openapi()["paths"]
    expected = {
        "/api/v1/datasets/validate",
        "/api/v1/datasets",
        "/api/v1/candidates/preflight",
        "/api/v1/experiments",
        "/api/v1/experiments/{experiment_id}/runs",
        "/api/v1/runs/{run_id}",
        "/api/v1/runs/{run_id}/cancel",
        "/api/v1/runs/{run_id}/events",
        "/api/v1/runs/{run_id}/attempts/{attempt_id}/images/{image_index}",
        "/api/v1/reviews/{review_id}",
        "/api/v1/reviews/{review_id}/submit",
        "/api/v1/reports/{run_id}",
        "/api/v1/demo",
        "/health/live",
        "/health/ready",
    }
    assert expected <= set(paths)
