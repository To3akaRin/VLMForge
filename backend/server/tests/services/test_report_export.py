from __future__ import annotations

import csv
import io

from app.services.workflow import WorkflowService


def test_failure_gallery_is_deterministic_bounded_and_reports_truncation() -> None:
    failures = [
        {
            "case_id": f"case-{index % 3}",
            "candidate_id": f"candidate-{index % 2}",
            "repeat_index": index,
            "attempt_id": f"attempt-{index:03d}",
        }
        for index in reversed(range(105))
    ]

    returned, summary = WorkflowService._bounded_failure_gallery(failures)

    assert len(returned) == 100
    assert returned == sorted(
        failures,
        key=lambda item: (
            item["case_id"],
            item["candidate_id"],
            item["repeat_index"],
            item["attempt_id"],
        ),
    )[:100]
    assert summary == {"total": 105, "returned": 100, "limit": 100, "truncated": True}


def test_readable_report_exports_explain_gates_and_escape_untrusted_text() -> None:
    dangerous_candidate = "=SUM(1,1)|<script>alert(1)</script>\nnext"
    decision = {
        "run_id": "run-1",
        "recommended_candidate_id": None,
        "report_digest": "digest-1",
        "candidates": [
            {
                "candidate_id": dangerous_candidate,
                "quality": 0.75,
                "p95_latency_ms": 123.4,
                "cost_per_success_usd": 0.004,
                "cost_source": "estimated",
                "coverage": 0.8,
                "schema_pass_rate": 0.7,
                "critical_rule_pass_rate": 0.6,
                "eligible": False,
                "pareto": False,
                "rejection_reasons": [
                    "@coverage<1|actual=0.8",
                    "<img src=x onerror=alert(1)>\nsecond line",
                ],
            }
        ],
    }

    contents = WorkflowService._report_contents(decision)
    markdown = contents["markdown"][1]
    html = contents["html"][1]
    csv_text = contents["csv"][1]

    assert "Cost source" in markdown
    assert "Coverage" in markdown
    assert "Schema pass" in markdown
    assert "Critical pass" in markdown
    assert "Rejection reasons" in markdown
    assert "estimated" in markdown
    assert "coverage&lt;1\\|actual=0.8" in markdown
    assert "<script>" not in markdown
    assert "<img" not in markdown

    assert "Cost source" in html
    assert "Coverage" in html
    assert "Schema pass" in html
    assert "Critical pass" in html
    assert "Rejection reasons" in html
    assert "<script>" not in html
    assert "<img" not in html
    assert "&lt;script&gt;" in html
    assert "&lt;img src=x onerror=alert(1)&gt; second line" in html

    exported = next(csv.DictReader(io.StringIO(csv_text)))
    assert exported["candidate_id"].startswith("'=SUM")
    assert exported["cost_source"] == "estimated"
    assert exported["coverage"] == "0.8"
    assert exported["schema_pass_rate"] == "0.7"
    assert exported["critical_rule_pass_rate"] == "0.6"
    assert exported["rejection_reasons"].startswith("'@coverage<1|actual=0.8")
    assert "\n" not in exported["rejection_reasons"]
