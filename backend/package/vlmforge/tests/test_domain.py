from __future__ import annotations

import pytest

from vlmforge.domain import (
    AdapterKind,
    CandidateSpec,
    DecisionGates,
    DecisionObjective,
    DecisionSpec,
    ExperimentProtocol,
    ExperimentSpec,
    RunGraphState,
)


def test_run_graph_state_is_a_public_small_state_contract() -> None:
    state: RunGraphState = {
        "run_id": "run-1",
        "status": "running",
        "attempt_ids": ["attempt-1"],
        "completed_attempt_ids": [],
    }

    assert state["run_id"] == "run-1"
    assert "images" not in RunGraphState.__annotations__
    assert "raw_responses" not in RunGraphState.__annotations__


def test_experiment_rejects_conflicting_concurrency_contracts() -> None:
    candidate = CandidateSpec(
        id="replay",
        name="Replay",
        adapter=AdapterKind.REPLAY,
        model="replay/model",
        concurrency=3,
    )

    with pytest.raises(ValueError, match="concurrency_per_candidate"):
        ExperimentSpec(
            name="conflicting concurrency",
            dataset_id="dataset-1",
            candidates=[candidate],
            protocol=ExperimentProtocol(concurrency_per_candidate=2),
            decision=DecisionSpec(
                gates=DecisionGates(),
                objective=DecisionObjective.COST,
            ),
        )
