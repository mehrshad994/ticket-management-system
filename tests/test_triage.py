
import json

import pytest

from models.customer import Customer
from models.enums import TicketPriority, TicketStatus

from models.ticket import Ticket

from ai.triage import triage_ticket

from utils.exceptions import LLMRequestError


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

class FakeLLMClient:

    model = "fake-model"

    def __init__(self, content):

        self._content = content
        self.calls = []

    def chat(self, messages, **kwargs):

        self.calls.append({
            "messages": messages,
            "kwargs": kwargs
        })

        from ai.client import LLMResponse

        return LLMResponse(
            content=self._content,
            model=self.model,
            input_tokens=20,
            output_tokens=15
        )


def sample_ticket():

    customer = Customer(
        customer_id=1,
        full_name="Sara Ahmadi",
        email="sara@example.com"
    )

    return Ticket(
        ticket_id=1,
        customer=customer,
        subject="Payment failed",
        description="My card was charged but the order failed."
    )


VALID_DECISION = {
    "priority": "High",
    "status": "Open",
    "department": "Billing",
    "reasoning": "Money was charged without an order.",
    "confidence": 0.9
}


# --------------------------------------------------
# SUCCESS PATH
# --------------------------------------------------

def test_triage_parses_valid_decision():

    client = FakeLLMClient(
        json.dumps(VALID_DECISION)
    )

    result = triage_ticket(client, sample_ticket())

    assert result.priority == TicketPriority.HIGH
    assert result.status == TicketStatus.OPEN
    assert result.department == "Billing"
    assert "Money was charged" in result.reasoning
    assert result.confidence == 0.9

    # Structured output was requested from the model.
    assert client.calls[0]["kwargs"]["json_mode"] is True
    assert client.calls[0]["kwargs"]["temperature"] == 0.0

    # The ticket was sent as untrusted JSON data.
    user_message = client.calls[0]["messages"][1]

    assert user_message["role"] == "user"
    assert "Payment failed" in user_message["content"]


def test_triage_parses_json_wrapped_in_markdown():

    content = (
        "```json\n"
        + json.dumps(VALID_DECISION)
        + "\n```"
    )

    client = FakeLLMClient(content)

    result = triage_ticket(client, sample_ticket())

    assert result.priority == TicketPriority.HIGH


def test_triage_confidence_is_clamped():

    decision = dict(VALID_DECISION, confidence=3.5)

    client = FakeLLMClient(json.dumps(decision))

    result = triage_ticket(client, sample_ticket())

    assert result.confidence == 1.0


def test_triage_defaults_missing_department():

    decision = dict(VALID_DECISION)
    decision.pop("department")

    client = FakeLLMClient(json.dumps(decision))

    result = triage_ticket(client, sample_ticket())

    assert result.department == "Support"


# --------------------------------------------------
# INVALID MODEL OUTPUT
# --------------------------------------------------

def test_triage_rejects_empty_response():

    client = FakeLLMClient("")

    with pytest.raises(LLMRequestError):
        triage_ticket(client, sample_ticket())


def test_triage_rejects_invalid_json():

    client = FakeLLMClient("I think it is urgent.")

    with pytest.raises(LLMRequestError):
        triage_ticket(client, sample_ticket())


def test_triage_rejects_unknown_priority():

    decision = dict(VALID_DECISION, priority="ASAP")

    client = FakeLLMClient(json.dumps(decision))

    with pytest.raises(LLMRequestError):
        triage_ticket(client, sample_ticket())


def test_triage_rejects_unknown_status():

    decision = dict(VALID_DECISION, status="Done")

    client = FakeLLMClient(json.dumps(decision))

    with pytest.raises(LLMRequestError):
        triage_ticket(client, sample_ticket())


def test_triage_rejects_missing_keys():

    decision = {
        "priority": "High",
        "status": "Open"
    }

    client = FakeLLMClient(json.dumps(decision))

    with pytest.raises(LLMRequestError):
        triage_ticket(client, sample_ticket())


def test_triage_rejects_non_numeric_confidence():

    decision = dict(VALID_DECISION, confidence="high")

    client = FakeLLMClient(json.dumps(decision))

    with pytest.raises(LLMRequestError):
        triage_ticket(client, sample_ticket())


def test_triage_result_as_dict():

    client = FakeLLMClient(json.dumps(VALID_DECISION))

    result = triage_ticket(client, sample_ticket())

    payload = result.as_dict()

    assert payload == {
        "priority": "High",
        "status": "Open",
        "department": "Billing",
        "reasoning": "Money was charged without an order.",
        "confidence": 0.9,
        "input_tokens": 20,
        "output_tokens": 15,
        "latency_ms": 0
    }
