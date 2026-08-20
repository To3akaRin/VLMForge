"""LangGraph 节点调用的持久化业务服务。"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
from collections import defaultdict
from html import escape
from typing import Any

from vlmforge.decision import apply_hard_gates, build_decision_report
from vlmforge.domain.models import (
    AdapterKind,
    AttemptStatus,
    BusinessRule,
    CandidateMetrics,
    CandidateSpec,
    CostSource,
    DecisionSpec,
    RunStatus,
)
from vlmforge.evaluation import (
    AttemptScore,
    aggregate_candidate_metrics,
    evaluate_business_rules,
    evaluate_json_schema,
    exact_consistency,
    field_metrics,
    parse_json_object,
)
from vlmforge.providers import (
    OpenAICompatibleAdapter,
    OpenRouterAdapter,
    ProviderError,
    ProviderRequest,
    ProviderUncertainError,
    ReplayAdapter,
)

from app.core.container import AppContainer
from app.core.logging import logger
from app.db.models import ArtifactModel
from app.repositories.runs import RunRepository

_FAILURE_GALLERY_LIMIT = 100
_FAILURE_OUTPUT_MAX_CHARS = 8_192
_REPORT_CANDIDATE_LIMIT = 64
_REPORT_REJECTION_LIMIT = 20
_REPORT_CELL_MAX_CHARS = 4_096


class WorkflowService:
    """每个方法自持短事务，适合 Worker 崩溃后从 checkpoint 重放。"""

    def __init__(self, container: AppContainer) -> None:
        self.container = container
        self._candidate_semaphores: dict[str, asyncio.Semaphore] = {}
        self._event_locks: dict[str, asyncio.Lock] = {}

    def _candidate_semaphore(self, candidate: CandidateSpec) -> asyncio.Semaphore:
        semaphore = self._candidate_semaphores.get(candidate.id)
        if semaphore is None:
            semaphore = asyncio.Semaphore(candidate.concurrency)
            self._candidate_semaphores[candidate.id] = semaphore
        return semaphore

    def _event_lock(self, run_id: str) -> asyncio.Lock:
        lock = self._event_locks.get(run_id)
        if lock is None:
            lock = asyncio.Lock()
            self._event_locks[run_id] = lock
        return lock

    async def _emit(
        self,
        run_id: str,
        event_type: str,
        status: str,
        node: str,
        **fields: Any,
    ) -> None:
        async with self._event_lock(run_id), self.container.session_factory() as session:
            event = await RunRepository(session).add_event(
                run_id,
                event_type=event_type,
                status=status,
                node=node,
                candidate_id=fields.get("candidate_id"),
                case_id=fields.get("case_id"),
                progress_completed=fields.get("progress_completed"),
                progress_total=fields.get("progress_total"),
                payload=fields.get("payload"),
            )
            await session.commit()
        await self.container.coordinator.publish_event(run_id, event.sequence)

    async def load_snapshot(self, run_id: str) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            run = await repository.get(run_id, for_update=True)
            if run is None:
                raise LookupError(f"run 不存在: {run_id}")
            if run.cancelled or await self.container.coordinator.is_cancelled(run_id):
                await repository.set_status(run, RunStatus.CANCELLED.value)
                await session.commit()
                return {"status": RunStatus.CANCELLED.value, "human_review": False}
            await repository.set_status(run, RunStatus.PREFLIGHT.value)
            human_review = bool(run.snapshot_json["experiment"].get("human_review", False))
            await session.commit()
        await self._emit(
            run_id, "run.preflight", RunStatus.PREFLIGHT.value, "load_snapshot"
        )
        return {"status": RunStatus.PREFLIGHT.value, "human_review": human_review}

    def _adapter(self, candidate: CandidateSpec) -> Any:
        if candidate.adapter is AdapterKind.OPENROUTER:
            return OpenRouterAdapter()
        if candidate.adapter is AdapterKind.OPENAI_COMPATIBLE:
            return OpenAICompatibleAdapter()
        records = candidate.parameters.get("replay_records", [])
        return ReplayAdapter({candidate.id: records if isinstance(records, list) else []})

    async def preflight(self, run_id: str) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            run = await RunRepository(session).get(run_id)
            if run is None:
                raise LookupError("run 不存在")
            schema = run.snapshot_json["dataset"]["schema"]
            candidates = [
                CandidateSpec.model_validate(value) for value in run.snapshot_json["candidates"]
            ]
            protocol = run.snapshot_json["experiment"].get("protocol", {})
            required_replay_records = max(
                int(protocol.get("repeats_per_case", 3)),
                int(protocol.get("warmup_requests_per_candidate", 1)),
            )
        results: list[dict[str, Any]] = []
        for candidate in candidates:
            validation = await self._adapter(candidate).validate(candidate, schema)
            route_is_fixed = (
                candidate.adapter is not AdapterKind.OPENROUTER
                or bool(candidate.provider_order)
            )
            replay_records = candidate.parameters.get("replay_records", [])
            replay_is_complete = (
                candidate.adapter is not AdapterKind.REPLAY
                or (
                    isinstance(replay_records, list)
                    and len(replay_records) >= required_replay_records
                )
            )
            results.append(
                {
                    "candidate_id": candidate.id,
                    "valid": validation.valid and route_is_fixed and replay_is_complete,
                    "errors": [
                        *validation.errors,
                        *(() if route_is_fixed else ("provider_order_required",)),
                        *(() if replay_is_complete else ("replay_records_insufficient",)),
                    ],
                    "warnings": list(validation.warnings),
                    "structured_output_mode": validation.effective_structured_output_mode,
                }
            )
        invalid = [item for item in results if not item["valid"]]
        if invalid:
            raise RuntimeError(
                "候选预检失败: " + ",".join(str(item["candidate_id"]) for item in invalid)
            )
        await self._emit(
            run_id,
            "run.preflight_succeeded",
            RunStatus.PREFLIGHT.value,
            "preflight",
            payload={"candidates": results},
        )
        return {"preflight": results}

    async def plan_attempts(self, run_id: str) -> dict[str, list[str]]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            run = await repository.get(run_id, for_update=True)
            if run is None:
                raise LookupError("run 不存在")
            attempts = await repository.plan_attempts(run)
            run.status = RunStatus.RUNNING.value
            run.summary_json = {
                **run.summary_json,
                "progress_completed": sum(
                    item.status in {"succeeded", "failed", "uncertain", "cancelled"}
                    for item in attempts
                ),
                "progress_total": len(attempts),
            }
            await session.commit()
            attempt_ids = [item.id for item in attempts]
            warmup_attempt_ids = [item.id for item in attempts if item.warmup]
            scored_attempt_ids = [item.id for item in attempts if not item.warmup]
        await self._emit(
            run_id,
            "run.planned",
            RunStatus.RUNNING.value,
            "plan_attempts",
            progress_completed=0,
            progress_total=len(attempt_ids),
        )
        return {
            "attempt_ids": attempt_ids,
            "warmup_attempt_ids": warmup_attempt_ids,
            "scored_attempt_ids": scored_attempt_ids,
        }

    async def prepare_attempt(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            attempt = await repository.get_attempt(attempt_id, for_update=True)
            if attempt is None or attempt.run_id != run_id:
                raise LookupError("attempt 不存在")
            if attempt.status in {"succeeded", "failed", "uncertain", "cancelled"}:
                return {"status": attempt.status, "reused": True}
            if attempt.status == AttemptStatus.RUNNING.value and attempt.stage != "prepared":
                # 已进入外部调用或后处理的 Attempt 不能被 checkpoint 重放降级。
                return {"status": attempt.status, "reused": True}
            if await self.container.coordinator.is_cancelled(run_id):
                attempt.status = AttemptStatus.CANCELLED.value
                attempt.stage = "cancelled"
                await session.commit()
                return {"status": attempt.status, "reused": False}
            if attempt.status == AttemptStatus.RUNNING.value:
                return {"status": attempt.status, "reused": True}
            attempt.status = AttemptStatus.RUNNING.value
            attempt.stage = "prepared"
            await session.commit()
            return {
                "status": attempt.status,
                "candidate_id": attempt.candidate_key,
                "case_id": attempt.case_id,
            }

    async def invoke_provider(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            attempt = await repository.get_attempt(attempt_id, for_update=True)
            if attempt is None or attempt.run_id != run_id:
                raise LookupError("attempt 不存在")
            if attempt.status != AttemptStatus.RUNNING.value or attempt.raw_artifact_id:
                return {"status": attempt.status}
            if attempt.stage == "invoking":
                # Worker 在付费请求期间中断后，无法证明 Provider 未执行；恢复时宁可
                # 标记 uncertain，也绝不自动产生第二次扣费。
                attempt.status = AttemptStatus.UNCERTAIN.value
                attempt.stage = "ambiguous"
                attempt.error_type = "ambiguous_provider_state"
                attempt.error_summary = "Provider 请求可能已发出，恢复时禁止自动重试"
                await session.commit()
                return {
                    "status": AttemptStatus.UNCERTAIN.value,
                    "error": "ambiguous_provider_state",
                }
            candidate_row = await repository.candidate(attempt.candidate_id)
            case = await repository.dataset_case(attempt.dataset_case_id)
            run = await repository.get(run_id)
            if candidate_row is None or case is None or run is None:
                raise LookupError("attempt 上下文不完整")
            candidate = CandidateSpec.model_validate(candidate_row.spec_json)
            prompt = str(run.snapshot_json["dataset"]["prompt"])
            schema = dict(run.snapshot_json["dataset"]["schema"])
            images_meta = list(case.images_json)
            variables = dict(case.variables_json)
            # 必须先提交 in-flight 状态，再调用外部 Provider。若随后进程消失，
            # checkpoint 恢复会命中上面的 uncertain 分支，而不是重复调用。
            attempt.stage = "invoking"
            await session.commit()
        images = [
            await self.container.object_store.get_bytes(str(item["object_key"]))
            for item in images_meta
        ]
        request = ProviderRequest(
            candidate=candidate,
            prompt=prompt,
            schema=schema,
            images=images,
            image_media_types=[str(item["media_type"]) for item in images_meta],
            request_id=attempt_id,
            variables=variables,
            replay_index=attempt.repeat_index,
        )
        try:
            async with self._candidate_semaphore(candidate):
                response = await self._adapter(candidate).invoke(request)
        except ProviderUncertainError as exc:
            await self._mark_attempt_error(
                attempt_id, AttemptStatus.UNCERTAIN.value, exc.code, "Provider 请求状态不确定"
            )
            return {"status": AttemptStatus.UNCERTAIN.value, "error": exc.code}
        except ProviderError as exc:
            await self._mark_attempt_error(
                attempt_id, AttemptStatus.FAILED.value, exc.code, str(exc)[:500]
            )
            return {"status": AttemptStatus.FAILED.value, "error": exc.code}

        raw = response.raw_text.encode("utf-8")
        object_key = f"runs/{run_id}/attempts/{attempt_id}/response.json"
        stored = await self.container.object_store.put_bytes(
            object_key, raw, "application/json; charset=utf-8"
        )
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            locked = await repository.get_attempt(attempt_id, for_update=True)
            if locked is None:
                raise LookupError("attempt 不存在")
            artifact = await repository.add_artifact(
                ArtifactModel(
                    run_id=run_id,
                    kind="provider_raw_response",
                    object_key=stored.object_key,
                    content_type=stored.content_type,
                    sha256=stored.sha256,
                    size_bytes=stored.size_bytes,
                    metadata_json={
                        "structured_output_mode": response.structured_output_mode,
                        "provider_metadata": response.metadata,
                    },
                )
            )
            locked.raw_artifact_id = artifact.id
            locked.provider_request_id = response.provider_request_id
            locked.provider_name = response.provider_name
            locked.latency_ms = response.latency_ms
            locked.usage_json = response.usage.model_dump(mode="json")
            locked.retry_count = response.retry_count
            locked.stage = "invoked"
            await session.commit()
        return {"status": AttemptStatus.RUNNING.value, "provider": response.provider_name}

    async def _mark_attempt_error(
        self, attempt_id: str, status: str, error_type: str, summary: str
    ) -> None:
        async with self.container.session_factory() as session:
            attempt = await RunRepository(session).get_attempt(attempt_id, for_update=True)
            if attempt is not None:
                attempt.status = status
                attempt.stage = "error"
                attempt.error_type = error_type
                attempt.error_summary = summary
                await session.commit()

    async def parse_output(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            attempt = await repository.get_attempt(attempt_id)
            if attempt is None or attempt.run_id != run_id:
                raise LookupError("attempt 不存在")
            if attempt.status != AttemptStatus.RUNNING.value:
                return {"status": attempt.status}
            if attempt.parsed_output_json is not None:
                return {"status": attempt.status, "parsed": True}
            artifact = await repository.artifact(str(attempt.raw_artifact_id))
            if artifact is None:
                raise LookupError("模型原文 artifact 不存在")
        raw = await self.container.object_store.get_bytes(artifact.object_key)
        try:
            parsed = parse_json_object(raw)
        except ValueError:
            await self._mark_attempt_error(
                attempt_id,
                AttemptStatus.FAILED.value,
                "json_parse_error",
                "模型输出不是有效 JSON 对象",
            )
            return {"status": AttemptStatus.FAILED.value, "error": "json_parse_error"}
        async with self.container.session_factory() as session:
            attempt = await RunRepository(session).get_attempt(attempt_id, for_update=True)
            if attempt is None:
                raise LookupError("attempt 不存在")
            attempt.parsed_output_json = parsed
            attempt.stage = "parsed"
            await session.commit()
        return {"status": AttemptStatus.RUNNING.value, "parsed": True}

    async def evaluate_schema(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            attempt = await repository.get_attempt(attempt_id)
            run = await repository.get(run_id)
            if attempt is None or run is None:
                raise LookupError("attempt 不存在")
            if attempt.status != AttemptStatus.RUNNING.value:
                return {"status": attempt.status}
            result = evaluate_json_schema(
                attempt.parsed_output_json or {}, run.snapshot_json["dataset"]["schema"]
            )
            await repository.upsert_evaluation(
                attempt.id,
                result.evaluator,
                score=result.score,
                passed=result.passed,
                severity=None,
                details=result.details,
            )
            attempt.stage = "schema_evaluated"
            await session.commit()
        return {"status": AttemptStatus.RUNNING.value, "schema_passed": result.passed}

    async def evaluate_rules(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            attempt = await repository.get_attempt(attempt_id)
            run = await repository.get(run_id)
            case = await repository.dataset_case(attempt.dataset_case_id) if attempt else None
            if attempt is None or run is None or case is None:
                raise LookupError("attempt 不存在")
            if attempt.status != AttemptStatus.RUNNING.value:
                return {"status": attempt.status}
            output = attempt.parsed_output_json or {}
            rules = [
                BusinessRule.model_validate(item)
                for item in run.snapshot_json["dataset"].get("rules", [])
            ]
            results = evaluate_business_rules(output, rules)
            for result in results:
                await repository.upsert_evaluation(
                    attempt.id,
                    result.evaluator,
                    score=result.score,
                    passed=result.passed,
                    severity=result.severity.value if result.severity else None,
                    details=result.details,
                )
            if case.expected_json is not None:
                fields = field_metrics(output, case.expected_json)
                await repository.upsert_evaluation(
                    attempt.id,
                    "field_f1",
                    score=fields.f1,
                    passed=bool(fields.exact_match),
                    severity=None,
                    details={
                        "exact_match": fields.exact_match,
                        "matched": fields.matched,
                        "predicted": fields.predicted,
                        "expected": fields.expected,
                        "precision": fields.precision,
                        "recall": fields.recall,
                        "f1": fields.f1,
                    },
                )
            attempt.stage = "rules_evaluated"
            await session.commit()
        return {"status": AttemptStatus.RUNNING.value, "rules": len(results)}

    async def evaluate_judge(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        """v0.1 仅保留显式节点；未配置 Judge 时不产生伪造分数。"""

        async with self.container.session_factory() as session:
            attempt = await RunRepository(session).get_attempt(attempt_id, for_update=True)
            if attempt is None or attempt.run_id != run_id:
                raise LookupError("attempt 不存在")
            if attempt.status == AttemptStatus.RUNNING.value:
                attempt.stage = "judge_skipped"
                await session.commit()
        return {"status": attempt.status, "judge": "not_configured"}

    async def persist_attempt(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        async with self._event_lock(run_id):
            return await self._persist_attempt_locked(run_id, attempt_id)

    async def _persist_attempt_locked(
        self, run_id: str, attempt_id: str
    ) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            attempt = await repository.get_attempt(attempt_id, for_update=True)
            run = await repository.get(run_id, for_update=True)
            if attempt is None or run is None:
                raise LookupError("attempt 不存在")
            if attempt.stage == "persisted":
                attempts = await repository.existing_attempts(run_id)
                completed = sum(
                    item.status in {"succeeded", "failed", "uncertain", "cancelled"}
                    for item in attempts
                )
                return {
                    "status": attempt.status,
                    "completed": completed,
                    "total": len(attempts),
                }
            if attempt.status == AttemptStatus.RUNNING.value:
                attempt.status = AttemptStatus.SUCCEEDED.value
            attempt.stage = "persisted"
            attempts = await repository.existing_attempts(run_id)
            completed = sum(
                item.status in {"succeeded", "failed", "uncertain", "cancelled"}
                for item in attempts
            )
            total = len(attempts)
            run.summary_json = {
                **run.summary_json,
                "progress_completed": completed,
                "progress_total": total,
            }
            event = await repository.add_event(
                run_id,
                event_type="attempt.finished",
                status=RunStatus.RUNNING.value,
                node="persist_attempt",
                candidate_id=attempt.candidate_key,
                case_id=attempt.case_id,
                progress_completed=completed,
                progress_total=total,
                payload={"attempt_id": attempt.id, "attempt_status": attempt.status},
            )
            await session.commit()
        await self.container.coordinator.publish_event(run_id, event.sequence)
        return {"status": attempt.status, "completed": completed, "total": total}

    @staticmethod
    def _cost_summary(attempts: list[Any]) -> dict[str, Any]:
        if not attempts:
            return {
                "request_count": 0,
                "total_cost_usd": 0.0,
                "cost_source": "not_applicable",
            }
        costs: list[float] = []
        sources: list[CostSource] = []
        for attempt in attempts:
            cost = attempt.usage_json.get("cost_usd")
            try:
                source = CostSource(str(attempt.usage_json.get("cost_source", "unknown")))
            except ValueError:
                source = CostSource.UNKNOWN
            if cost is None or source is CostSource.UNKNOWN:
                return {
                    "request_count": len(attempts),
                    "total_cost_usd": None,
                    "cost_source": CostSource.UNKNOWN.value,
                }
            costs.append(float(cost))
            sources.append(source)
        source = (
            CostSource.ESTIMATED
            if CostSource.ESTIMATED in sources
            else CostSource.ACTUAL
        )
        return {
            "request_count": len(attempts),
            "total_cost_usd": round(sum(costs), 12),
            "cost_source": source.value,
        }

    @staticmethod
    def _mean(values: list[float]) -> float | None:
        return sum(values) / len(values) if values else None

    @staticmethod
    def _bounded_output(output: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
        if output is None:
            return {}, False
        serialized = json.dumps(
            output,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        if len(serialized) <= _FAILURE_OUTPUT_MAX_CHARS:
            return output, False
        return {
            "_vlmforge_truncated": True,
            "preview": serialized[:_FAILURE_OUTPUT_MAX_CHARS],
        }, True

    @staticmethod
    def _bounded_failure_gallery(
        failures: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], dict[str, int | bool]]:
        ordered = sorted(
            failures,
            key=lambda item: (
                str(item.get("case_id", "")),
                str(item.get("candidate_id", "")),
                int(item.get("repeat_index", 0)),
                str(item.get("attempt_id", "")),
            ),
        )
        returned = ordered[:_FAILURE_GALLERY_LIMIT]
        return returned, {
            "total": len(ordered),
            "returned": len(returned),
            "limit": _FAILURE_GALLERY_LIMIT,
            "truncated": len(ordered) > len(returned),
        }

    @staticmethod
    def _attempt_evaluation_summary(
        attempt_status: str,
        rows: list[Any],
    ) -> tuple[bool, bool, dict[str, Any]]:
        succeeded = attempt_status == AttemptStatus.SUCCEEDED.value
        schema = next(
            (row for row in rows if row.evaluator == "json_schema_draft_2020_12"),
            None,
        )
        critical_rows = sorted(
            (row for row in rows if row.severity == "critical"),
            key=lambda row: row.evaluator,
        )
        schema_passed = bool(succeeded and schema is not None and schema.passed)
        critical_passed = bool(
            succeeded and all(bool(row.passed) for row in critical_rows)
        )

        schema_details = schema.details_json if schema is not None else {}
        raw_schema_errors = schema_details.get("errors", [])
        safe_schema_errors: list[dict[str, Any]] = []
        if isinstance(raw_schema_errors, list):
            for item in raw_schema_errors[:10]:
                if not isinstance(item, dict):
                    continue
                safe_schema_errors.append(
                    {
                        key: str(item[key])[:500]
                        for key in ("path", "schema_path", "validator", "message")
                        if key in item
                    }
                )
        critical_summaries: list[dict[str, Any]] = []
        for row in critical_rows[:20]:
            details = row.details_json if isinstance(row.details_json, dict) else {}
            summary: dict[str, Any] = {
                "rule_id": str(
                    details.get("rule_id") or row.evaluator.removeprefix("business_rule:")
                )[:160],
                "passed": bool(row.passed),
                "description": str(details.get("description", ""))[:500],
            }
            for key in ("result", "error_type", "message"):
                if key not in details:
                    continue
                value = details.get(key)
                if isinstance(value, (bool, int, float, str)) or value is None:
                    summary[key] = value if not isinstance(value, str) else value[:500]
            critical_summaries.append(summary)
        field = next((row for row in rows if row.evaluator == "field_f1"), None)
        field_summary: dict[str, Any] | None = None
        if field is not None:
            details = field.details_json if isinstance(field.details_json, dict) else {}
            field_summary = {
                key: details[key]
                for key in ("exact_match", "precision", "recall", "f1")
                if key in details
            }
        return schema_passed, critical_passed, {
            "schema": {
                "passed": schema_passed,
                "error_count": int(schema_details.get("error_count", len(safe_schema_errors))),
                "errors": safe_schema_errors,
                "truncated": bool(schema_details.get("truncated", False))
                or (
                    isinstance(raw_schema_errors, list)
                    and len(raw_schema_errors) > len(safe_schema_errors)
                ),
            },
            "critical_rules": critical_summaries,
            "field": field_summary,
        }

    @staticmethod
    def _failure_type(
        attempt_status: str,
        error_type: str | None,
        schema_passed: bool,
        critical_passed: bool,
    ) -> str | None:
        if attempt_status == AttemptStatus.UNCERTAIN.value:
            return "Uncertain provider result"
        if attempt_status == AttemptStatus.CANCELLED.value:
            return "Cancelled"
        if attempt_status != AttemptStatus.SUCCEEDED.value:
            return "JSON parse failure" if error_type == "json_parse_error" else "Request failure"
        if not schema_passed:
            return "Schema failure"
        if not critical_passed:
            return "Critical rule failure"
        return None

    async def aggregate(self, run_id: str) -> list[dict[str, Any]]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            run = await repository.get(run_id, for_update=True)
            if run is None:
                raise LookupError("run 不存在")
            attempts = await repository.existing_attempts(run_id)
            evaluation_pairs = await repository.evaluations_for_run(run_id)
            evaluations: dict[str, list[Any]] = defaultdict(list)
            for evaluation, attempt in evaluation_pairs:
                evaluations[attempt.id].append(evaluation)
            by_candidate: dict[str, list[Any]] = defaultdict(list)
            for attempt in attempts:
                by_candidate[attempt.candidate_key].append(attempt)

            dataset_cases: dict[str, Any] = {}
            labeled_case_ids: set[str] = set()
            for dataset_case_id in sorted({item.dataset_case_id for item in attempts}):
                case = await repository.dataset_case(dataset_case_id)
                if case is None:
                    continue
                dataset_cases[dataset_case_id] = case
                if case.expected_json is not None:
                    labeled_case_ids.add(dataset_case_id)
            configured_rules = run.snapshot_json["dataset"].get("rules", [])
            has_warning_rules = any(
                str(rule.get("severity")) == "warning"
                for rule in configured_rules
                if isinstance(rule, dict)
            )

            metrics: list[CandidateMetrics] = []
            operational_metrics: dict[str, dict[str, Any]] = {}
            candidate_costs: dict[str, dict[str, Any]] = {}
            provider_routing: dict[str, dict[str, Any]] = {}
            candidate_names: dict[str, str] = {}
            for candidate_id, candidate_attempts in sorted(by_candidate.items()):
                formal = [item for item in candidate_attempts if not item.warmup]
                if not formal:
                    continue
                candidate = await repository.candidate(formal[0].candidate_id)
                candidate_names[candidate_id] = (
                    candidate.name if candidate is not None else candidate_id
                )
                scores: list[AttemptScore] = []
                for attempt in candidate_attempts:
                    rows = evaluations[attempt.id]
                    schema = next(
                        (row for row in rows if row.evaluator == "json_schema_draft_2020_12"),
                        None,
                    )
                    critical = [row for row in rows if row.severity == "critical"]
                    field = next((row for row in rows if row.evaluator == "field_f1"), None)
                    try:
                        cost_source = CostSource(
                            str(attempt.usage_json.get("cost_source", "unknown"))
                        )
                    except ValueError:
                        cost_source = CostSource.UNKNOWN
                    succeeded = attempt.status == AttemptStatus.SUCCEEDED.value
                    scores.append(
                        AttemptScore(
                            status=AttemptStatus(attempt.status),
                            quality=(
                                float(field.score)
                                if field is not None and field.score is not None
                                else None
                            ),
                            schema_passed=bool(succeeded and schema and schema.passed),
                            critical_rules_passed=bool(
                                succeeded and all(bool(row.passed) for row in critical)
                            ),
                            latency_ms=attempt.latency_ms,
                            cost_usd=(
                                float(attempt.usage_json["cost_usd"])
                                if attempt.usage_json.get("cost_usd") is not None
                                else None
                            ),
                            cost_source=cost_source,
                            warmup=attempt.warmup,
                        )
                    )
                candidate_metric = aggregate_candidate_metrics(
                    candidate_id,
                    scores,
                    bootstrap_seed=42,
                    bootstrap_samples=2_000,
                )
                metrics.append(candidate_metric)

                successes = [
                    item for item in formal if item.status == AttemptStatus.SUCCEEDED.value
                ]
                warning_values: list[float] = []
                field_exact: list[float] = []
                field_precision: list[float] = []
                field_recall: list[float] = []
                field_f1_values: list[float] = []
                errors: dict[str, int] = defaultdict(int)
                outputs_by_case: dict[str, list[dict[str, Any]]] = defaultdict(list)
                for attempt in formal:
                    rows = evaluations[attempt.id]
                    succeeded = attempt.status == AttemptStatus.SUCCEEDED.value
                    if has_warning_rules:
                        warning_rows = [row for row in rows if row.severity == "warning"]
                        warning_values.append(
                            float(succeeded and all(bool(row.passed) for row in warning_rows))
                        )
                    if attempt.dataset_case_id in labeled_case_ids:
                        field = next(
                            (row for row in rows if row.evaluator == "field_f1"), None
                        )
                        details = field.details_json if field is not None else {}
                        field_exact.append(float(details.get("exact_match", 0)))
                        field_precision.append(float(details.get("precision", 0)))
                        field_recall.append(float(details.get("recall", 0)))
                        field_f1_values.append(
                            float(field.score) if field and field.score is not None else 0.0
                        )
                    if succeeded and attempt.parsed_output_json is not None:
                        outputs_by_case[attempt.case_id].append(attempt.parsed_output_json)
                    if not succeeded:
                        error_key = attempt.error_type or attempt.status
                        errors[error_key] += 1
                consistency_by_case = {
                    case_id: exact_consistency(outputs)
                    for case_id, outputs in sorted(outputs_by_case.items())
                }
                operational_metrics[candidate_id] = {
                    "attempt_count": len(formal),
                    "request_success_rate": len(successes) / len(formal),
                    "retry_free_success_rate": (
                        sum(item.retry_count == 0 for item in successes) / len(formal)
                    ),
                    "json_parse_rate": (
                        sum(item.parsed_output_json is not None for item in formal)
                        / len(formal)
                    ),
                    "schema_pass_rate": candidate_metric.schema_pass_rate,
                    "critical_rule_pass_rate": candidate_metric.critical_rule_pass_rate,
                    "warning_rule_pass_rate": self._mean(warning_values),
                    "field_exact_match": self._mean(field_exact),
                    "field_precision": self._mean(field_precision),
                    "field_recall": self._mean(field_recall),
                    "field_f1": self._mean(field_f1_values),
                    "consistency": {
                        "case_count": len(consistency_by_case),
                        "mean_modal_fraction": self._mean(
                            [item.modal_fraction for item in consistency_by_case.values()]
                        ),
                        "mean_pairwise_agreement": self._mean(
                            [item.pairwise_agreement for item in consistency_by_case.values()]
                        ),
                        "unique_outputs_by_case": {
                            case_id: item.unique_outputs
                            for case_id, item in consistency_by_case.items()
                        },
                    },
                    "error_type_distribution": dict(sorted(errors.items())),
                }
                candidate_costs[candidate_id] = {
                    "candidate_inference": self._cost_summary(formal),
                    "warmup": self._cost_summary(
                        [item for item in candidate_attempts if item.warmup]
                    ),
                }
                structured_modes: set[str] = set()
                adapter_metadata_keys: set[str] = set()
                cache_statuses: set[str] = set()
                openrouter_routes: dict[str, Any] = {}
                structured_fallbacks: dict[str, Any] = {}
                metadata_recorded_count = 0
                for attempt in candidate_attempts:
                    if attempt.raw_artifact_id is None:
                        continue
                    artifact = await repository.artifact(attempt.raw_artifact_id)
                    if artifact is None:
                        continue
                    mode = artifact.metadata_json.get("structured_output_mode")
                    if isinstance(mode, str):
                        structured_modes.add(mode)
                    provider_metadata = artifact.metadata_json.get("provider_metadata")
                    if not isinstance(provider_metadata, dict) or not provider_metadata:
                        continue
                    metadata_recorded_count += 1
                    adapter_metadata_keys.update(str(key) for key in provider_metadata)
                    cache_status = provider_metadata.get("cache_status")
                    if isinstance(cache_status, str):
                        cache_statuses.add(cache_status)
                    route = provider_metadata.get("openrouter_metadata")
                    if route is not None:
                        route_key = json.dumps(
                            route, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                        )
                        openrouter_routes[route_key] = route
                    fallback = provider_metadata.get("structured_output_fallback")
                    if fallback is not None:
                        fallback_key = json.dumps(
                            fallback,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        )
                        structured_fallbacks[fallback_key] = fallback
                provider_routing[candidate_id] = {
                    "actual_providers": sorted(
                        {
                            str(item.provider_name)
                            for item in candidate_attempts
                            if item.provider_name
                        }
                    ),
                    "structured_output_modes": sorted(structured_modes),
                    "metadata_recorded_count": metadata_recorded_count,
                    "adapter_metadata_keys": sorted(adapter_metadata_keys),
                    "cache_statuses": sorted(cache_statuses),
                    "structured_output_fallbacks": [
                        structured_fallbacks[key] for key in sorted(structured_fallbacks)
                    ],
                    "openrouter_route_observations": [
                        openrouter_routes[key] for key in sorted(openrouter_routes)
                    ],
                }

            formal_attempts = sorted(
                (item for item in attempts if not item.warmup),
                key=lambda item: (
                    item.case_id,
                    item.candidate_key,
                    item.repeat_index,
                    item.id,
                ),
            )
            evaluation_summaries: dict[
                str, tuple[bool, bool, dict[str, Any]]
            ] = {}
            representatives: dict[tuple[str, str], Any] = {}
            all_failures: list[dict[str, Any]] = []
            for attempt in formal_attempts:
                summary = self._attempt_evaluation_summary(
                    attempt.status,
                    evaluations[attempt.id],
                )
                evaluation_summaries[attempt.id] = summary
                schema_passed, critical_passed, safe_evaluations = summary
                representatives.setdefault(
                    (attempt.case_id, attempt.candidate_key),
                    attempt,
                )
                failure_type = self._failure_type(
                    attempt.status,
                    attempt.error_type,
                    schema_passed,
                    critical_passed,
                )
                if failure_type is None:
                    continue
                dataset_case = dataset_cases.get(attempt.dataset_case_id)
                images = list(dataset_case.images_json) if dataset_case is not None else []
                bounded_output, output_truncated = self._bounded_output(
                    attempt.parsed_output_json
                )
                failure: dict[str, Any] = {
                    "id": attempt.id,
                    "attempt_id": attempt.id,
                    "case_id": attempt.case_id,
                    "case_name": attempt.case_id,
                    "candidate_id": attempt.candidate_key,
                    "candidate_name": candidate_names.get(
                        attempt.candidate_key, attempt.candidate_key
                    ),
                    "failure_type": failure_type,
                    "failure_code": attempt.error_type,
                    "status": attempt.status,
                    "attempt": attempt.repeat_index + 1,
                    "repeat_index": attempt.repeat_index,
                    "timestamp": attempt.updated_at.isoformat(),
                    "image_url": (
                        f"/api/v1/runs/{run_id}/attempts/{attempt.id}/images/0"
                        if images
                        else ""
                    ),
                    "image_count": len(images),
                    "output": bounded_output,
                    "parsed_output": bounded_output,
                    "output_truncated": output_truncated,
                    "evaluation_summary": safe_evaluations,
                }
                schema_errors = safe_evaluations["schema"]["errors"]
                failed_rules = [
                    item
                    for item in safe_evaluations["critical_rules"]
                    if not item["passed"]
                ]
                if failure_type == "Schema failure" and schema_errors:
                    first_error = schema_errors[0]
                    failure.update(
                        {
                            "rule_id": f"schema:{first_error.get('validator', 'validation')}",
                            "rule": str(first_error.get("message", "Schema validation failed")),
                            "expected": [str(first_error.get("schema_path", ""))],
                            "actual": str(first_error.get("path", "$")),
                        }
                    )
                elif failed_rules:
                    first_rule = failed_rules[0]
                    failure.update(
                        {
                            "rule_id": str(first_rule["rule_id"]),
                            "rule": str(first_rule.get("description", "Critical rule failed")),
                            "expected": ["true"],
                            "actual": str(first_rule.get("result", False)),
                        }
                    )
                all_failures.append(failure)

            case_results: list[dict[str, Any]] = []
            for (case_id, candidate_id), attempt in sorted(
                representatives.items(),
                key=lambda item: (item[0][0], item[0][1]),
            ):
                schema_passed, critical_passed, _ = evaluation_summaries[attempt.id]
                if attempt.status == AttemptStatus.UNCERTAIN.value:
                    case_status = "uncertain"
                elif (
                    attempt.status == AttemptStatus.SUCCEEDED.value
                    and schema_passed
                    and critical_passed
                ):
                    case_status = "passed"
                else:
                    case_status = "failed"
                case_results.append(
                    {
                        "attempt_id": attempt.id,
                        "case_id": case_id,
                        "candidate_id": candidate_id,
                        "candidate_name": candidate_names.get(candidate_id, candidate_id),
                        "repeat_index": attempt.repeat_index,
                        "status": case_status,
                        "attempt_status": attempt.status,
                        "schema_passed": schema_passed,
                        "critical_rules_passed": critical_passed,
                        "latency_ms": attempt.latency_ms,
                        "cost_usd": attempt.usage_json.get("cost_usd"),
                        "cost_source": str(
                            attempt.usage_json.get("cost_source", CostSource.UNKNOWN.value)
                        ),
                    }
                )
            failures, failure_summary = self._bounded_failure_gallery(all_failures)
            run.status = RunStatus.AGGREGATING.value
            run.summary_json = {
                **run.summary_json,
                "candidate_metrics": [item.model_dump(mode="json") for item in metrics],
                "operational_metrics": operational_metrics,
                "provider_routing": provider_routing,
                "cases": case_results,
                "failures": failures,
                "failure_summary": failure_summary,
                "cost_accounting": {
                    "candidates": candidate_costs,
                    "judge": {
                        "request_count": 0,
                        "total_cost_usd": 0.0,
                        "status": "not_configured",
                    },
                    "warmup_and_judge_excluded_from_candidate_metrics": True,
                },
            }
            await session.commit()
        await self._emit(
            run_id,
            "run.aggregated",
            RunStatus.AGGREGATING.value,
            "aggregate",
            payload={"candidate_count": len(metrics)},
        )
        return [item.model_dump(mode="json") for item in metrics]

    async def prepare_review(self, run_id: str) -> dict[str, Any]:
        should_emit = False
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            run = await repository.get(run_id, for_update=True)
            if run is None:
                raise LookupError("run 不存在")
            attempts = await repository.existing_attempts(run_id)
            selected: dict[str, dict[str, Any]] = defaultdict(dict)
            for attempt in attempts:
                if (
                    attempt.warmup
                    or attempt.status != AttemptStatus.SUCCEEDED.value
                    or attempt.parsed_output_json is None
                ):
                    continue
                existing = selected[attempt.case_id].get(attempt.candidate_key)
                if existing is None or attempt.repeat_index < existing.repeat_index:
                    selected[attempt.case_id][attempt.candidate_key] = attempt
            cases: list[dict[str, Any]] = []
            hidden_mapping: dict[str, Any] = {}
            for case_id, by_candidate in sorted(selected.items()):
                options: list[dict[str, Any]] = []
                ordered = sorted(
                    by_candidate.values(),
                    key=lambda item: hashlib.sha256(
                        f"{run_id}:{case_id}:{item.candidate_key}".encode()
                    ).hexdigest(),
                )
                for attempt in ordered:
                    option_id = hashlib.sha256(
                        f"{run_id}:{case_id}:{attempt.candidate_key}:option".encode()
                    ).hexdigest()[:16]
                    options.append(
                        {"option_id": option_id, "output": attempt.parsed_output_json}
                    )
                    hidden_mapping[option_id] = {
                        "candidate_id": attempt.candidate_key,
                        "attempt_id": attempt.id,
                        "case_id": case_id,
                    }
                if len(options) >= 2:
                    case_payload: dict[str, Any] = {
                        "case_id": case_id,
                        "options": options,
                    }
                    dataset_case = await repository.dataset_case(
                        ordered[0].dataset_case_id
                    )
                    if (
                        dataset_case is not None
                        and isinstance(dataset_case.images_json, list)
                        and dataset_case.images_json
                    ):
                        # Attempt IDs are opaque and the endpoint is scoped to this run.
                        # All candidates receive the same frozen case image, so this does
                        # not reveal which anonymous option came from which candidate.
                        case_payload["image_url"] = (
                            f"/api/v1/runs/{run_id}/attempts/{ordered[0].id}/images/0"
                        )
                    cases.append(case_payload)
            prompt = {
                "kind": "blind_candidate_review",
                "instructions": "在不知道模型身份的情况下比较候选输出质量",
                "cases": cases,
            }
            if not cases:
                run.status = RunStatus.AGGREGATING.value
                run.summary_json = {
                    **run.summary_json,
                    "review_id": None,
                    "review_status": "skipped",
                }
                await session.commit()
                return {"review_id": None, "prompt": prompt, "skipped": True}
            existing = next(
                (
                    item
                    for item in await repository.reviews(run_id)
                    if item.review_key == "blind-review"
                ),
                None,
            )
            review = await repository.ensure_review(
                run_id,
                "blind-review",
                prompt,
                metadata={"option_mapping": hidden_mapping},
            )
            should_emit = existing is None
            run.summary_json = {
                **run.summary_json,
                "review_id": review.id,
                "review_status": review.status,
            }
            if review.status != "completed":
                run.status = RunStatus.WAITING_REVIEW.value
            await session.commit()
        if should_emit:
            await self._emit(
                run_id,
                "run.waiting_review",
                RunStatus.WAITING_REVIEW.value,
                "human_review",
                payload={"review_id": review.id},
            )
        return {
            "review_id": review.id,
            "prompt": review.prompt_json,
            "skipped": False,
        }

    async def apply_gates(self, run_id: str) -> list[dict[str, Any]]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            run = await repository.get(run_id, for_update=True)
            if run is None:
                raise LookupError("run 不存在")
            decision = DecisionSpec.model_validate(run.snapshot_json["experiment"]["decision"])
            metrics = [
                CandidateMetrics.model_validate(item)
                for item in run.summary_json.get("candidate_metrics", [])
            ]
            gated = [apply_hard_gates(item, decision.gates) for item in metrics]
            run.summary_json = {
                **run.summary_json,
                "gated_metrics": [item.model_dump(mode="json") for item in gated],
            }
            await session.commit()
        return [item.model_dump(mode="json") for item in gated]

    async def compute_pareto(self, run_id: str) -> dict[str, Any]:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            run = await repository.get(run_id, for_update=True)
            if run is None:
                raise LookupError("run 不存在")
            decision = DecisionSpec.model_validate(run.snapshot_json["experiment"]["decision"])
            metrics = [
                CandidateMetrics.model_validate(item)
                for item in run.summary_json.get("candidate_metrics", [])
            ]
            report = build_decision_report(run_id, metrics, decision)
            review_wins: dict[str, int] = defaultdict(int)
            for review in await repository.reviews(run_id):
                if review.status != "completed" or review.response_json is None:
                    continue
                mapping = review.metadata_json.get("option_mapping", {})
                for response in review.response_json.get("decisions", []):
                    option = mapping.get(response.get("winner_option_id"), {})
                    candidate_id = option.get("candidate_id")
                    if candidate_id:
                        review_wins[str(candidate_id)] += 1
            report_payload = dict(report.model_dump(mode="json"))
            report_payload["operational_metrics"] = dict(
                run.summary_json.get("operational_metrics", {})
            )
            report_payload["cost_accounting"] = dict(
                run.summary_json.get("cost_accounting", {})
            )
            report_payload["provider_routing"] = dict(
                run.summary_json.get("provider_routing", {})
            )
            if review_wins:
                report_payload["human_review"] = {
                    "wins": dict(sorted(review_wins.items())),
                    "does_not_override_hard_gates": True,
                }
            run.summary_json = {
                **run.summary_json,
                "decision_report": report_payload,
            }
            await session.commit()
        return report_payload

    async def publish_report(self, run_id: str) -> str:
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            existing_report = await repository.report(run_id)
            if existing_report is not None:
                return existing_report.id
            run = await repository.get(run_id)
            if run is None:
                raise LookupError("run 不存在")
            decision = dict(run.summary_json["decision_report"])
        contents = self._report_contents(decision)
        artifact_ids: dict[str, str] = {}
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            for format_name, (content_type, text) in contents.items():
                content = text.encode("utf-8")
                key = f"runs/{run_id}/reports/report.{self._extension(format_name)}"
                stored = await self.container.object_store.put_bytes(key, content, content_type)
                artifact = await repository.add_artifact(
                    ArtifactModel(
                        run_id=run_id,
                        kind=f"report_{format_name}",
                        object_key=stored.object_key,
                        content_type=stored.content_type,
                        sha256=stored.sha256,
                        size_bytes=stored.size_bytes,
                        metadata_json={"format": format_name},
                    )
                )
                artifact_ids[format_name] = artifact.id
            report = await repository.upsert_report(
                run_id, str(decision["report_digest"]), decision, artifact_ids
            )
            run = await repository.get(run_id, for_update=True)
            assert run is not None
            attempts = await repository.existing_attempts(run_id)
            terminal_status = (
                RunStatus.PARTIAL.value
                if any(item.status in {"failed", "uncertain"} for item in attempts)
                else RunStatus.CANCELLED.value
                if run.cancelled
                else RunStatus.COMPLETED.value
            )
            await repository.set_status(run, terminal_status)
            event = await repository.add_event(
                run_id,
                event_type="run.report_published",
                status=terminal_status,
                node="publish_report",
                payload={"report_id": report.id, "report_digest": report.report_digest},
            )
            await session.commit()
        await self.container.coordinator.publish_event(run_id, event.sequence)
        return report.id

    @staticmethod
    def _extension(format_name: str) -> str:
        return {"json": "json", "markdown": "md", "html": "html", "csv": "csv"}[
            format_name
        ]

    @staticmethod
    def _report_text(value: Any, *, max_chars: int = _REPORT_CELL_MAX_CHARS) -> str:
        if value is None:
            return "unknown"
        if isinstance(value, bool):
            return str(value).lower()
        text = str(value).replace("\r", " ").replace("\n", " ")
        if len(text) <= max_chars:
            return text
        return f"{text[: max_chars - 1]}…"

    @classmethod
    def _report_rejection_reasons(cls, row: dict[str, Any]) -> str:
        raw_reasons = row.get("rejection_reasons", [])
        if isinstance(raw_reasons, list):
            source = raw_reasons
        elif raw_reasons is None:
            source = []
        else:
            source = [raw_reasons]
        reasons = [
            cls._report_text(item, max_chars=500)
            for item in source[:_REPORT_REJECTION_LIMIT]
        ]
        if len(source) > _REPORT_REJECTION_LIMIT:
            reasons.append(f"…(+{len(source) - _REPORT_REJECTION_LIMIT} more)")
        return cls._report_text("; ".join(reasons)) if reasons else ""

    @classmethod
    def _readable_report_rows(cls, decision: dict[str, Any]) -> list[dict[str, str]]:
        raw_rows = decision.get("candidates", [])
        if not isinstance(raw_rows, list):
            return []
        rows: list[dict[str, str]] = []
        for raw_row in raw_rows[:_REPORT_CANDIDATE_LIMIT]:
            if not isinstance(raw_row, dict):
                continue
            rows.append(
                {
                    "candidate_id": cls._report_text(
                        raw_row.get("candidate_id", ""), max_chars=500
                    ),
                    "quality": cls._report_text(raw_row.get("quality")),
                    "coverage": cls._report_text(raw_row.get("coverage")),
                    "schema_pass_rate": cls._report_text(raw_row.get("schema_pass_rate")),
                    "critical_rule_pass_rate": cls._report_text(
                        raw_row.get("critical_rule_pass_rate")
                    ),
                    "p95_latency_ms": cls._report_text(raw_row.get("p95_latency_ms")),
                    "cost_per_success_usd": cls._report_text(
                        raw_row.get("cost_per_success_usd")
                    ),
                    "cost_source": cls._report_text(raw_row.get("cost_source")),
                    "eligible": cls._report_text(raw_row.get("eligible")),
                    "pareto": cls._report_text(raw_row.get("pareto")),
                    "rejection_reasons": cls._report_rejection_reasons(raw_row),
                }
            )
        return rows

    @classmethod
    def _report_contents(cls, decision: dict[str, Any]) -> dict[str, tuple[str, str]]:
        json_text = json.dumps(decision, ensure_ascii=False, indent=2, sort_keys=True)
        rows = cls._readable_report_rows(decision)
        headers = [
            "Candidate",
            "Quality",
            "Coverage",
            "Schema pass",
            "Critical pass",
            "P95 ms",
            "Cost USD",
            "Cost source",
            "Eligible",
            "Pareto",
            "Rejection reasons",
        ]
        fieldnames = [
            "candidate_id",
            "quality",
            "coverage",
            "schema_pass_rate",
            "critical_rule_pass_rate",
            "p95_latency_ms",
            "cost_per_success_usd",
            "cost_source",
            "eligible",
            "pareto",
            "rejection_reasons",
        ]

        def markdown_cell(value: str) -> str:
            return (
                escape(value, quote=False)
                .replace("\\", "\\\\")
                .replace("|", "\\|")
            )

        markdown_lines = [
            "# VLMForge Decision Report",
            "",
            f"- Run: {markdown_cell(cls._report_text(decision.get('run_id')))}",
            "- Recommended: "
            f"{markdown_cell(cls._report_text(decision.get('recommended_candidate_id')))}",
            f"- Digest: {markdown_cell(cls._report_text(decision.get('report_digest')))}",
            "",
            f"| {' | '.join(headers)} |",
            "|---|---:|---:|---:|---:|---:|---:|:---|:---:|:---:|---|",
        ]
        for row in rows:
            markdown_lines.append(
                f"| {' | '.join(markdown_cell(row[field]) for field in fieldnames)} |"
            )
        markdown = "\n".join(markdown_lines) + "\n"
        recommended = escape(cls._report_text(decision.get("recommended_candidate_id")))
        html = (
            "<!doctype html><meta charset='utf-8'><title>VLMForge Report</title>"
            "<style>body{font-family:system-ui;max-width:1200px;margin:40px auto}"
            "table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:8px}"
            "td{overflow-wrap:anywhere}"
            "</style><h1>VLMForge Decision Report</h1>"
            f"<p>Recommended: <strong>{recommended}</strong></p>"
            "<table><thead><tr>"
            + "".join(f"<th>{escape(header)}</th>" for header in headers)
            + "</tr></thead><tbody>"
            + "".join(
                "<tr>"
                + "".join(f"<td>{escape(row[field])}</td>" for field in fieldnames)
                + "</tr>"
                for row in rows
            )
            + "</tbody></table>"
        )
        csv_buffer = io.StringIO()
        writer = csv.DictWriter(
            csv_buffer,
            fieldnames=fieldnames,
            extrasaction="ignore",
        )
        writer.writeheader()
        safe_rows: list[dict[str, Any]] = []
        for row in rows:
            safe_row: dict[str, Any] = {}
            for field in fieldnames:
                value = row[field]
                if value.lstrip(" \t").startswith(("=", "+", "-", "@")):
                    value = "'" + value
                safe_row[field] = value
            safe_rows.append(safe_row)
        writer.writerows(safe_rows)
        return {
            "json": ("application/json; charset=utf-8", json_text),
            "markdown": ("text/markdown; charset=utf-8", markdown),
            "html": ("text/html; charset=utf-8", html),
            "csv": ("text/csv; charset=utf-8", csv_buffer.getvalue()),
        }

    async def fail_run(self, run_id: str, error: Exception) -> None:
        logger.exception("LangGraph运行失败 run_id={} error_type={}", run_id, type(error).__name__)
        async with self.container.session_factory() as session:
            repository = RunRepository(session)
            run = await repository.get(run_id, for_update=True)
            if run is None:
                return
            await repository.set_status(
                run, RunStatus.FAILED.value, error_summary="运行工作流失败"
            )
            event = await repository.add_event(
                run_id,
                event_type="run.failed",
                status=RunStatus.FAILED.value,
                node="worker",
                payload={"error_type": type(error).__name__},
            )
            await session.commit()
        await self.container.coordinator.publish_event(run_id, event.sequence)
