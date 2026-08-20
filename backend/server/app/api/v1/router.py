from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.routers import candidates, datasets, demo, experiments, reports, reviews, runs

api_router = APIRouter()
api_router.include_router(datasets.router)
api_router.include_router(candidates.router)
api_router.include_router(experiments.router)
api_router.include_router(runs.router)
api_router.include_router(reviews.router)
api_router.include_router(reports.router)
api_router.include_router(demo.router)
