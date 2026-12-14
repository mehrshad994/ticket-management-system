
import json
import time

from dataclasses import dataclass, field

from models.customer import Customer
from models.enums import TicketPriority, TicketStatus

from models.ticket import Ticket

from ai.triage import triage_ticket

from utils.exceptions import LLMError


# --------------------------------------------------
# DATASET
# --------------------------------------------------

@dataclass(frozen=True)
class EvalCase:

    ticket_id: int
    subject: str
    description: str
    expected_priority: TicketPriority
    expected_status: TicketStatus
    expected_department: str


def load_cases(path) -> list:
    """Read a JSONL dataset of triage cases."""

    cases = []

    with open(path, encoding="utf-8") as handle:

        for line_number, line in enumerate(handle, start=1):

            line = line.strip()

            if not line:
                continue

            try:
                entry = json.loads(line)

            except ValueError as error:
                raise ValueError(
                    f"Line {line_number}: invalid JSON."
                ) from error

            cases.append(
                _build_case(entry, line_number)
            )

    if not cases:
        raise ValueError("Dataset contains no cases.")

    return cases


def _build_case(entry: dict, line_number: int) -> EvalCase:

    if not isinstance(entry, dict):
        raise ValueError(
            f"Line {line_number}: entry must be an object."
        )

    expected = entry.get("expected")

    if not isinstance(expected, dict):
        raise ValueError(
            f"Line {line_number}: missing 'expected' object."
        )

    missing = [
        key for key in ("ticket_id", "subject", "description")
        if key not in entry
    ]

    if missing:
        raise ValueError(
            f"Line {line_number}: missing keys: "
            f"{', '.join(missing)}"
        )

    try:
        priority = TicketPriority(expected["priority"])

    except (KeyError, ValueError) as error:
        raise ValueError(
            f"Line {line_number}: invalid expected priority."
        ) from error

    try:
        ticket_status = TicketStatus(expected["status"])

    except (KeyError, ValueError) as error:
        raise ValueError(
            f"Line {line_number}: invalid expected status."
        ) from error

    department = expected.get("department")

    if not isinstance(department, str) or not department.strip():
        raise ValueError(
            f"Line {line_number}: invalid expected department."
        )

    return EvalCase(
        ticket_id=entry["ticket_id"],
        subject=entry["subject"],
        description=entry["description"],
        expected_priority=priority,
        expected_status=ticket_status,
        expected_department=department.strip()
    )


def build_ticket(case: EvalCase) -> Ticket:

    customer = Customer(
        customer_id=case.ticket_id,
        full_name="Eval Customer",
        email=f"eval{case.ticket_id}@example.com"
    )

    return Ticket(
        ticket_id=case.ticket_id,
        customer=customer,
        subject=case.subject,
        description=case.description
    )


# --------------------------------------------------
# OUTCOMES
# --------------------------------------------------

@dataclass
class EvalOutcome:

    case: EvalCase
    result: object | None = None
    error: str | None = None
    latency_ms: int = 0

    @property
    def succeeded(self) -> bool:
        return self.result is not None and self.error is None

    @property
    def priority_correct(self) -> bool:

        return (
            self.succeeded
            and self.result.priority == self.case.expected_priority
        )

    @property
    def status_correct(self) -> bool:

        return (
            self.succeeded
            and self.result.status == self.case.expected_status
        )

    @property
    def department_correct(self) -> bool:

        return (
            self.succeeded
            and self.result.department
            == self.case.expected_department
        )

    @property
    def exact_match(self) -> bool:

        return (
            self.priority_correct
            and self.status_correct
            and self.department_correct
        )


@dataclass
class EvalReport:

    outcomes: list = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.outcomes)

    @property
    def succeeded(self) -> list:
        return [
            outcome for outcome in self.outcomes
            if outcome.succeeded
        ]

    @property
    def failed(self) -> list:
        return [
            outcome for outcome in self.outcomes
            if not outcome.succeeded
        ]

    def _accuracy(self, predicate) -> float:

        if not self.succeeded:
            return 0.0

        correct = sum(
            1 for outcome in self.succeeded
            if predicate(outcome)
        )

        return correct / len(self.succeeded)

    @property
    def priority_accuracy(self) -> float:
        return self._accuracy(lambda o: o.priority_correct)

    @property
    def status_accuracy(self) -> float:
        return self._accuracy(lambda o: o.status_correct)

    @property
    def department_accuracy(self) -> float:
        return self._accuracy(lambda o: o.department_correct)

    @property
    def exact_accuracy(self) -> float:
        return self._accuracy(lambda o: o.exact_match)

    @property
    def total_input_tokens(self) -> int:

        return sum(
            outcome.result.input_tokens or 0
            for outcome in self.succeeded
        )

    @property
    def total_output_tokens(self) -> int:

        return sum(
            outcome.result.output_tokens or 0
            for outcome in self.succeeded
        )

    @property
    def mean_latency_ms(self) -> float:

        if not self.succeeded:
            return 0.0

        return sum(
            outcome.latency_ms
            for outcome in self.succeeded
        ) / len(self.succeeded)

    @property
    def mismatches(self) -> list:

        entries = []

        for outcome in self.outcomes:

            if not outcome.succeeded:
                entries.append({
                    "ticket_id": outcome.case.ticket_id,
                    "error": outcome.error
                })
                continue

            if outcome.exact_match:
                continue

            entry = {
                "ticket_id": outcome.case.ticket_id
            }

            if not outcome.priority_correct:
                entry["priority"] = {
                    "expected": (
                        outcome.case.expected_priority.value
                    ),
                    "actual": outcome.result.priority.value
                }

            if not outcome.status_correct:
                entry["status"] = {
                    "expected": (
                        outcome.case.expected_status.value
                    ),
                    "actual": outcome.result.status.value
                }

            if not outcome.department_correct:
                entry["department"] = {
                    "expected": (
                        outcome.case.expected_department
                    ),
                    "actual": outcome.result.department
                }

            entry["reasoning"] = outcome.result.reasoning

            entries.append(entry)

        return entries

    def as_dict(self) -> dict:

        return {
            "cases": self.total,
            "succeeded": len(self.succeeded),
            "errors": len(self.failed),
            "priority_accuracy": round(
                self.priority_accuracy, 3
            ),
            "status_accuracy": round(
                self.status_accuracy, 3
            ),
            "department_accuracy": round(
                self.department_accuracy, 3
            ),
            "exact_accuracy": round(
                self.exact_accuracy, 3
            ),
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "mean_latency_ms": round(self.mean_latency_ms),
            "mismatches": self.mismatches
        }


# --------------------------------------------------
# RUNNER
# --------------------------------------------------

def run_evaluation(
    client,
    cases: list,
    rate_limit_retries: int = 0,
    rate_limit_delay: float = 0.0
) -> EvalReport:
    """Run every case; optionally wait and retry on HTTP 429."""

    report = EvalReport()

    for case in cases:

        outcome = EvalOutcome(case=case)

        attempts_left = max(0, rate_limit_retries)

        while True:

            started_at = time.perf_counter()

            try:
                outcome.result = triage_ticket(
                    client,
                    build_ticket(case)
                )
                outcome.error = None

            except LLMError as error:
                outcome.error = str(error)

            outcome.latency_ms = int(
                (time.perf_counter() - started_at) * 1000
            )

            rate_limited = (
                outcome.error is not None
                and "429" in outcome.error
            )

            if not rate_limited or attempts_left <= 0:
                break

            attempts_left -= 1
            outcome.result = None
            time.sleep(rate_limit_delay)

        report.outcomes.append(outcome)

    return report
