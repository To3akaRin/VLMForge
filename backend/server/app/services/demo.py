from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from vlmforge.domain.models import (
    AdapterKind,
    CandidateSpec,
    DecisionGates,
    DecisionObjective,
    DecisionSpec,
    ExperimentProtocol,
    ExperimentSpec,
)

from app.core.container import AppContainer
from app.db.models import ArtifactModel, DatasetCaseModel, DatasetModel
from app.schemas.runs import RunDetail
from app.services.experiments import ExperimentService
from app.services.runs import RunService

_DEMO_DIGEST = hashlib.sha256(b"vlmforge-retail-replay-demo-v2-navy-hoodie").hexdigest()
_DEMO_IMAGE_PATH = Path(__file__).resolve().parents[1] / "assets" / "navy-hoodie.png"


class DemoService:
    def __init__(self, container: AppContainer) -> None:
        self.container = container

    async def create(self, session: AsyncSession) -> RunDetail:
        dataset = await session.scalar(
            select(DatasetModel).where(DatasetModel.digest == _DEMO_DIGEST)
        )
        if dataset is None:
            dataset = await self._create_dataset(session)
        spec = ExperimentSpec(
            name="Retail Replay Demo",
            dataset_id=dataset.id,
            candidates=[
                self._candidate(
                    "balanced",
                    "Replay Balanced",
                    {"category": "hoodie", "color": "navy"},
                    cost=0.002,
                    latency=650,
                ),
                self._candidate(
                    "cheap-invalid",
                    "Replay Cheap Invalid",
                    {"color": "navy"},
                    cost=0.001,
                    latency=420,
                ),
            ],
            protocol=ExperimentProtocol(
                repeats_per_case=3,
                warmup_requests_per_candidate=1,
                concurrency_per_candidate=2,
                random_seed=42,
            ),
            decision=DecisionSpec(
                gates=DecisionGates(
                    min_schema_pass_rate=1,
                    min_critical_rule_pass_rate=1,
                    min_coverage=1,
                    max_p95_latency_ms=2_000,
                    max_cost_per_success_usd=0.01,
                ),
                objective=DecisionObjective.COST,
                tie_breakers=[DecisionObjective.LATENCY],
            ),
            human_review=False,
        )
        experiment = await ExperimentService().create(session, spec)
        return await RunService(self.container).create(
            session,
            experiment.id,
            idempotency_key=f"demo:{uuid4()}",
        )

    async def _create_dataset(self, session: AsyncSession) -> DatasetModel:
        dataset_id = str(uuid4())
        object_key = f"datasets/{dataset_id}/images/navy-hoodie.png"
        image_bytes = await asyncio.to_thread(_DEMO_IMAGE_PATH.read_bytes)
        stored = await self.container.object_store.put_bytes(
            object_key,
            image_bytes,
            "image/png",
        )
        manifest = {
            "schema_version": 1,
            "name": "retail-replay-demo",
            "version": "1.0",
            "description": "无需 API Key 的确定性零售商品演示",
            "prompt_path": "prompt.txt",
            "schema_path": "schema.json",
            "rules_path": "rules.json",
            "cases_path": "cases.jsonl",
            "image_preprocessing_version": "v1",
        }
        dataset = DatasetModel(
            id=dataset_id,
            name="retail-replay-demo",
            version="1.0",
            description="无需 API Key 的确定性零售商品演示",
            digest=_DEMO_DIGEST,
            manifest_json=manifest,
            prompt_text="提取商品的 category 与 color，并只返回 JSON。",
            schema_json={
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ["hoodie"]},
                    "color": {"type": "string"},
                },
                "required": ["category", "color"],
                "additionalProperties": False,
            },
            rules_json=[
                {
                    "id": "category_required",
                    "severity": "critical",
                    "description": "category 必须是 hoodie",
                    "logic": {"==": [{"var": "category"}, "hoodie"]},
                }
            ],
            object_prefix=f"datasets/{dataset_id}",
            case_count=3,
        )
        session.add(dataset)
        # Artifact/Case 只保存 dataset_id，没有 ORM relationship 可供 SQLAlchemy
        # 推导 flush 顺序；先落父记录，确保 PostgreSQL/启用外键的 SQLite 一致。
        await session.flush()
        for index in range(3):
            session.add(
                DatasetCaseModel(
                    dataset_id=dataset_id,
                    case_id=f"hoodie-{index + 1}",
                    images_json=[
                        {
                            "object_key": object_key,
                            "media_type": "image/png",
                            "raw_sha256": stored.sha256,
                            "normalized_sha256": stored.sha256,
                        }
                    ],
                    variables_json={"sku": f"DEMO-{index + 1}"},
                    expected_json={"category": "hoodie", "color": "navy"},
                    tags_json=["demo", "retail"],
                )
            )
        session.add(
            ArtifactModel(
                dataset_id=dataset_id,
                kind="dataset_image",
                object_key=stored.object_key,
                content_type=stored.content_type,
                sha256=stored.sha256,
                size_bytes=stored.size_bytes,
                metadata_json={
                    "license": "MIT",
                    "source": "app/assets/navy-hoodie.png",
                    "provenance": (
                        "2026-08-20 使用 OpenAI image generation 为 VLMForge 生成；"
                        "虚构、无品牌零售商品"
                    ),
                },
            )
        )
        await session.commit()
        return dataset

    @staticmethod
    def _candidate(
        candidate_id: str,
        name: str,
        content: dict[str, str],
        *,
        cost: float,
        latency: float,
    ) -> CandidateSpec:
        records = [
            {
                "id": f"{candidate_id}-{index}",
                "content": content,
                "latency_ms": latency,
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 20,
                    "total_tokens": 120,
                    "cost_usd": cost,
                },
                "metadata": {"fixture": "retail-demo-v2"},
            }
            for index in range(3)
        ]
        return CandidateSpec(
            id=candidate_id,
            name=name,
            adapter=AdapterKind.REPLAY,
            model=f"replay/{candidate_id}",
            parameters={"replay_records": records},
        )
