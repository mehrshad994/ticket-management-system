
import json

import pytest

from ai.client import LLMResponse, ToolCall

from utils.exceptions import LLMRequestError

from tests.test_api import (
    client,
    auth_headers,
    auth_headers_as,
    create_customer,
    post_ticket,
    create_customer_account,
    create_agent_account
)


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

class FakeLLM:
    """Stands in for the real model in API tests."""

    model = "fake-model"

    def __init__(self, responses):

        self._responses = list(responses)
        self.calls = []

    def chat(self, messages, tools=None, **kwargs):

        self.calls.append({
            "messages": list(messages),
            "tools": tools or [],
            "kwargs": kwargs
        })

        if not self._responses:
            raise AssertionError(
                "FakeLLM ran out of scripted responses."
            )

        next_response = self._responses.pop(0)

        if isinstance(next_response, Exception):
            raise next_response

        return next_response


TRIAGE_DECISION = {
    "priority": "Urgent",
    "status": "Open",
    "department": "Billing",
    "reasoning": "A payment failed for a blocked customer.",
    "confidence": 0.95
}


def install_fake_llm(client, responses):

    fake = FakeLLM(responses)
    client.app.state.llm_client = fake

    return fake


# --------------------------------------------------
# AUTHORIZATION
# --------------------------------------------------

def test_triage_requires_token(client):

    post_ticket(client, 900)

    response = client.post(
        "/tickets/900/ai/triage"
    )

    assert response.status_code == 401


def test_triage_is_forbidden_for_customers(client):

    create_customer_account(
        client,
        customer_id=700,
        user_id=700
    )

    post_ticket(client, 901)

    headers = auth_headers_as(
        client,
        "customer700@example.com",
        "CustomerPassword123!"
    )

    response = client.post(
        "/tickets/901/ai/triage",
        headers=headers
    )

    assert response.status_code == 403


def test_triage_is_forbidden_for_unassigned_agents(client):

    create_agent_account(
        client,
        agent_id=701,
        user_id=701
    )

    post_ticket(client, 902)

    headers = auth_headers_as(
        client,
        "agent701@novastore.com",
        "AgentPassword123!"
    )

    response = client.post(
        "/tickets/902/ai/triage",
        headers=headers
    )

    assert response.status_code == 404


# --------------------------------------------------
# TRIAGE ENDPOINT
# --------------------------------------------------

def test_triage_returns_suggestion(client):

    post_ticket(client, 910)

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=json.dumps(TRIAGE_DECISION),
                model="fake-model",
                input_tokens=40,
                output_tokens=25
            )
        ]
    )

    response = client.post(
        "/tickets/910/ai/triage",
        headers=auth_headers(client)
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["ticket_id"] == 910
    assert payload["current_priority"] == "Medium"
    assert payload["suggested_priority"] == "Urgent"
    assert payload["current_status"] == "Open"
    assert payload["suggested_status"] == "Open"
    assert payload["department"] == "Billing"
    assert payload["confidence"] == 0.95
    assert payload["model"] == "fake-model"


def test_triage_unknown_ticket_returns_404(client):

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=json.dumps(TRIAGE_DECISION),
                model="fake-model"
            )
        ]
    )

    response = client.post(
        "/tickets/999999/ai/triage",
        headers=auth_headers(client)
    )

    assert response.status_code == 404


def test_triage_without_configured_model_returns_503(client):

    post_ticket(client, 911)

    client.app.state.llm_client = None

    response = client.post(
        "/tickets/911/ai/triage",
        headers=auth_headers(client)
    )

    assert response.status_code == 503


def test_triage_model_failure_returns_502(client):

    post_ticket(client, 912)

    install_fake_llm(
        client,
        [
            LLMRequestError(
                "Model provider error (HTTP 429)"
            )
        ]
    )

    response = client.post(
        "/tickets/912/ai/triage",
        headers=auth_headers(client)
    )

    assert response.status_code == 502
    assert "Model request failed" in response.json()["detail"]


# --------------------------------------------------
# ASSISTANT ENDPOINT
# --------------------------------------------------

def test_assistant_runs_tool_loop(client):

    post_ticket(client, 920)

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=None,
                model="fake-model",
                tool_calls=[
                    ToolCall(
                        id="call_1",
                        name="get_ticket",
                        arguments={"ticket_id": 920}
                    )
                ],
                input_tokens=15,
                output_tokens=8
            ),
            LLMResponse(
                content="This is a test ticket.",
                model="fake-model",
                input_tokens=60,
                output_tokens=12
            )
        ]
    )

    response = client.post(
        "/tickets/920/ai/assistant",
        json={"instruction": "Summarize this ticket."},
        headers=auth_headers(client)
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["content"] == "This is a test ticket."
    assert payload["steps"] == 2
    assert payload["stopped_reason"] == "completed"
    assert payload["input_tokens"] == 75
    assert payload["output_tokens"] == 20

    assert len(payload["tool_executions"]) == 1

    execution = payload["tool_executions"][0]

    assert execution["name"] == "get_ticket"
    assert execution["arguments"] == {"ticket_id": 920}
    assert "Test Ticket 920" in execution["result"]


def test_assistant_requires_instruction(client):

    post_ticket(client, 921)

    install_fake_llm(client, [])

    response = client.post(
        "/tickets/921/ai/assistant",
        json={},
        headers=auth_headers(client)
    )

    assert response.status_code == 422


def test_assistant_without_model_returns_503(client):

    post_ticket(client, 922)

    client.app.state.llm_client = None

    response = client.post(
        "/tickets/922/ai/assistant",
        json={"instruction": "Summarize it."},
        headers=auth_headers(client)
    )

    assert response.status_code == 503


# --------------------------------------------------
# DRAFT REPLY ENDPOINT (RAG)
# --------------------------------------------------

def test_draft_reply_requires_token(client):

    post_ticket(client, 930)

    response = client.post(
        "/tickets/930/ai/draft-reply"
    )

    assert response.status_code == 401


def test_draft_reply_is_forbidden_for_customers(client):

    create_customer_account(
        client,
        customer_id=702,
        user_id=702
    )

    post_ticket(client, 931)

    headers = auth_headers_as(
        client,
        "customer702@example.com",
        "CustomerPassword123!"
    )

    response = client.post(
        "/tickets/931/ai/draft-reply",
        headers=headers
    )

    assert response.status_code == 403


def test_draft_reply_without_index_returns_503(client):

    post_ticket(client, 932)

    client.app.state.rag_index = None

    response = client.post(
        "/tickets/932/ai/draft-reply",
        headers=auth_headers(client)
    )

    assert response.status_code == 503
    assert "Knowledge base" in response.json()["detail"]


def test_draft_reply_returns_grounded_draft(client):

    create_customer(client, 1933)

    client.post(
        "/tickets/",
        json={
            "ticket_id": 933,
            "customer_id": 1933,
            "subject": "Refund not received yet",
            "description": (
                "I returned my jacket last week. "
                "Where is my refund?"
            ),
            "priority": "Medium"
        },
        headers=auth_headers(client)
    )

    fake = install_fake_llm(
        client,
        [
            LLMResponse(
                content=(
                    "Refunds arrive in 5 to 10 business "
                    "days. [Refunds and Billing]"
                ),
                model="fake-model",
                input_tokens=50,
                output_tokens=20
            )
        ]
    )

    response = client.post(
        "/tickets/933/ai/draft-reply",
        headers=auth_headers(client)
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["ticket_id"] == 933
    assert "5 to 10 business days" in payload["reply"]
    assert payload["sources"]
    assert payload["model"] == "fake-model"
    assert payload["input_tokens"] == 50
    assert payload["latency_ms"] >= 0

    # Retrieval ran against the real knowledge index and
    # found the refunds article for this ticket.
    assert payload["retrieved"]
    assert payload["retrieved"][0]["score"] > 0
    assert payload["retrieved"][0]["title"] == (
        "Refunds and Billing"
    )

    # The prompt carried both the ticket and the context.
    user_message = fake.calls[0]["messages"][1]["content"]

    assert "Refund not received yet" in user_message
    assert "CONTEXT:" in user_message


def test_draft_reply_model_failure_returns_502(client):

    post_ticket(client, 934)

    install_fake_llm(
        client,
        [
            LLMRequestError(
                "Model provider error (HTTP 429)"
            )
        ]
    )

    response = client.post(
        "/tickets/934/ai/draft-reply",
        headers=auth_headers(client)
    )

    assert response.status_code == 502


def test_draft_reply_unknown_ticket_returns_404(client):

    install_fake_llm(client, [])

    response = client.post(
        "/tickets/999999/ai/draft-reply",
        headers=auth_headers(client)
    )

    assert response.status_code == 404
