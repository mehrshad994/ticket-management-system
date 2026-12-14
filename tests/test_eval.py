
import json

import pytest

from models.enums import TicketPriority, TicketStatus

from ai.client import LLMResponse

from ai.evaluation import (
    EvalCase,
    EvalOutcome,
    EvalReport,
    build_ticket,
    load_cases,
    run_evaluation
)

from utils.exceptions import LLMRequestError


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

class FakeLLMClient:

    model = "fake-model"

    def __init__(self, responses):

        self._responses = list(responses)
        self.calls = 0

    def chat(self, messages, **kwargs):

        self.calls += 1

        if not self._responses:
            raise AssertionError("Ran out of responses.")

        next_response = self._responses.pop(0)

        if isinstance(next_response, Exception):
            raise next_response

        return next_response


def decision(
    priority="Medium",
    status="Open",
    department="Technical",
    confidence=0.9
):

    return json.dumps({
        "priority": priority,
        "status": status,
        "department": department,
        "reasoning": "Synthetic reasoning.",
        "confidence": confidence
    })


def response(content):

    return LLMResponse(
        content=content,
        model="fake-model",
        input_tokens=10,
        output_tokens=5,
        latency_ms=1
    )


def sample_cases():

    return [
        EvalCase(
            ticket_id=1,
            subject="Site is down",
            description="Every page returns 500.",
            expected_priority=TicketPriority.URGENT,
            expected_status=TicketStatus.OPEN,
            expected_department="Technical"
        ),
        EvalCase(
            ticket_id=2,
            subject="Typo in FAQ",
            description="Word missing on page 3.",
            expected_priority=TicketPriority.LOW,
            expected_status=TicketStatus.OPEN,
            expected_department="General"
        )
    ]


def write_dataset(tmp_path, lines):

    path = tmp_path / "dataset.jsonl"

    path.write_text(
        "\n".join(lines),
        encoding="utf-8"
    )

    return path


# --------------------------------------------------
# DATASET LOADING
# --------------------------------------------------

def test_load_cases_parses_jsonl(tmp_path):

    path = write_dataset(tmp_path, [
        json.dumps({
            "ticket_id": 1,
            "subject": "s",
            "description": "d",
            "expected": {
                "priority": "High",
                "status": "Open",
                "department": "Billing"
            }
        })
    ])

    cases = load_cases(path)

    assert len(cases) == 1
    assert cases[0].expected_priority == TicketPriority.HIGH
    assert cases[0].expected_department == "Billing"


def test_load_cases_rejects_invalid_priority(tmp_path):

    path = write_dataset(tmp_path, [
        json.dumps({
            "ticket_id": 1,
            "subject": "s",
            "description": "d",
            "expected": {
                "priority": "ASAP",
                "status": "Open",
                "department": "Billing"
            }
        })
    ])

    with pytest.raises(ValueError, match="priority"):
        load_cases(path)


def test_load_cases_rejects_missing_expected(tmp_path):

    path = write_dataset(tmp_path, [
        json.dumps({
            "ticket_id": 1,
            "subject": "s",
            "description": "d"
        })
    ])

    with pytest.raises(ValueError, match="expected"):
        load_cases(path)


def test_load_cases_rejects_empty_dataset(tmp_path):

    path = write_dataset(tmp_path, [])

    with pytest.raises(ValueError, match="no cases"):
        load_cases(path)


def test_shipped_dataset_is_valid():

    from pathlib import Path

    dataset = (
        Path(__file__).resolve().parent.parent
        / "evals" / "triage_dataset.jsonl"
    )

    cases = load_cases(dataset)

    # The set must cover every priority and enough
    # variety to be a meaningful benchmark.
    priorities = {
        case.expected_priority for case in cases
    }

    assert priorities == set(TicketPriority)
    assert len(cases) >= 15

    departments = {
        case.expected_department for case in cases
    }

    assert departments >= {
        "Billing", "Technical", "Account", "General"
    }

    statuses = {
        case.expected_status for case in cases
    }

    assert TicketStatus.RESOLVED in statuses
    assert TicketStatus.CLOSED in statuses


def test_sealed_and_heldout_sets_are_valid():
    """Offline sanity check only - no model calls."""

    from pathlib import Path

    root = Path(__file__).resolve().parent.parent

    for name, minimum in (
        ("triage_heldout.jsonl", 10),
        ("triage_test.jsonl", 8)
    ):

        cases = load_cases(root / "evals" / name)

        assert len(cases) >= minimum

        ids = [case.ticket_id for case in cases]

        assert len(ids) == len(set(ids))

        priorities = {
            case.expected_priority for case in cases
        }

        assert priorities == set(TicketPriority)


def test_build_ticket_uses_case_content():

    cases = sample_cases()
    ticket = build_ticket(cases[0])

    assert ticket.ticket_id == 1
    assert ticket.subject == "Site is down"
    assert ticket.customer.customer_id == 1


# --------------------------------------------------
# REPORT MATH
# --------------------------------------------------

def make_outcome(case, **overrides):

    result = overrides.get("result")

    if "result" not in overrides and "error" not in overrides:
        from ai.triage import TriageResult

        result = TriageResult(
            priority=case.expected_priority,
            status=case.expected_status,
            department=case.expected_department,
            reasoning="ok",
            confidence=0.9,
            input_tokens=10,
            output_tokens=5,
            latency_ms=100
        )

    return EvalOutcome(
        case=case,
        result=result,
        error=overrides.get("error"),
        latency_ms=overrides.get("latency_ms", 100)
    )


def test_report_accuracy_perfect_match():

    cases = sample_cases()
    report = EvalReport(
        outcomes=[make_outcome(case) for case in cases]
    )

    assert report.priority_accuracy == 1.0
    assert report.status_accuracy == 1.0
    assert report.department_accuracy == 1.0
    assert report.exact_accuracy == 1.0
    assert report.total_input_tokens == 20
    assert report.mean_latency_ms == 100.0
    assert report.mismatches == []


def test_report_counts_mismatches_and_errors():

    from ai.triage import TriageResult

    cases = sample_cases()

    wrong = TriageResult(
        priority=TicketPriority.LOW,
        status=TicketStatus.CLOSED,
        department="General",
        reasoning="wrong on purpose",
        confidence=0.5,
        input_tokens=10,
        output_tokens=5
    )

    report = EvalReport(
        outcomes=[
            make_outcome(cases[0], result=wrong),
            EvalOutcome(
                case=cases[1],
                error="Model provider error (HTTP 429)"
            )
        ]
    )

    # Errors are excluded from accuracy denominators.
    assert len(report.succeeded) == 1
    assert len(report.failed) == 1
    assert report.priority_accuracy == 0.0
    assert report.exact_accuracy == 0.0

    mismatches = report.mismatches

    assert len(mismatches) == 2
    assert mismatches[0]["priority"] == {
        "expected": "Urgent",
        "actual": "Low"
    }
    assert "error" in mismatches[1]

    payload = report.as_dict()

    assert payload["cases"] == 2
    assert payload["errors"] == 1
    assert payload["priority_accuracy"] == 0.0


def test_report_with_only_errors():
    """Accuracy must not divide by zero."""

    cases = sample_cases()

    report = EvalReport(
        outcomes=[
            EvalOutcome(case=case, error="boom")
            for case in cases
        ]
    )

    assert report.priority_accuracy == 0.0
    assert report.mean_latency_ms == 0.0
    assert report.mismatches[0]["error"] == "boom"


# --------------------------------------------------
# RUNNER
# --------------------------------------------------

def test_run_evaluation_with_fake_client():

    cases = sample_cases()

    client = FakeLLMClient([
        response(decision(
            priority="Urgent",
            status="Open",
            department="Technical"
        )),
        response(decision(
            priority="Low",
            status="Open",
            department="General"
        ))
    ])

    report = run_evaluation(client, cases)

    assert report.exact_accuracy == 1.0
    assert report.total == 2
    assert client.calls == 2
    assert report.total_input_tokens == 20


def test_run_evaluation_records_model_errors():

    cases = sample_cases()

    client = FakeLLMClient([
        LLMRequestError("Model provider error (HTTP 429)"),
        response(decision(
            priority="Low",
            status="Open",
            department="General"
        ))
    ])

    report = run_evaluation(client, cases)

    assert len(report.failed) == 1
    assert "429" in report.failed[0].error
    assert report.priority_accuracy == 1.0


def test_run_evaluation_retries_rate_limited_cases(
    monkeypatch
):

    sleeps = []

    monkeypatch.setattr(
        "ai.evaluation.time.sleep",
        lambda seconds: sleeps.append(seconds)
    )

    cases = sample_cases()

    client = FakeLLMClient([
        LLMRequestError("Request failed: HTTP 429"),
        response(decision(
            priority="Urgent",
            status="Open",
            department="Technical"
        )),
        response(decision(
            priority="Low",
            status="Open",
            department="General"
        ))
    ])

    report = run_evaluation(
        client,
        cases,
        rate_limit_retries=1,
        rate_limit_delay=15.0
    )

    assert report.exact_accuracy == 1.0
    assert sleeps == [15.0]


def test_run_evaluation_stops_retrying_non_rate_limits(
    monkeypatch
):

    sleeps = []

    monkeypatch.setattr(
        "ai.evaluation.time.sleep",
        lambda seconds: sleeps.append(seconds)
    )

    cases = sample_cases()

    client = FakeLLMClient([
        LLMRequestError("Model provider error (HTTP 500)"),
        response(decision(
            priority="Low",
            status="Open",
            department="General"
        ))
    ])

    report = run_evaluation(
        client,
        cases,
        rate_limit_retries=3,
        rate_limit_delay=15.0
    )

    assert len(report.failed) == 1
    assert sleeps == []
