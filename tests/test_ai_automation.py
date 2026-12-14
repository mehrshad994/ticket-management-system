
"""Tests for the autonomous AI layer.

Covers the two event-driven features:

- background triage queued when a ticket is created
- the follow-up watcher that drafts replies for
  neglected open tickets

The suite stays hermetic: every model call is a scripted
FakeLLM response, and no test ever hits the network.
"""

import json
import sqlite3

from ai.automation import FollowUpWatcher
from ai.client import LLMResponse
from ai.rate_limit import SlidingWindowRateLimiter

from utils.exceptions import LLMRequestError

from tests.test_api import (
    client,
    auth_headers,
    auth_headers_as,
    post_ticket,
    create_customer_account,
    FakeLLM
)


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


def enable_auto_triage(client):

    client.app.state.ai_auto_triage = True


def backdate_ticket(client, ticket_id, hours=48):
    """Make a ticket look untouched for `hours` hours."""

    with sqlite3.connect(
        client.app.state.storage.file_path
    ) as connection:

        connection.execute(
            """
            UPDATE tickets
            SET updated_at = datetime('now', ?)
            WHERE ticket_id = ?
            """,
            (f"-{int(hours)} hours", ticket_id)
        )


def make_watcher(client, **overrides):

    options = {
        "state": client.app.state,
        "interval_seconds": 1.0,
        "stale_hours": 24.0,
        "max_per_tick": 3
    }
    options.update(overrides)

    return FollowUpWatcher(**options)


# --------------------------------------------------
# AUTO-TRIAGE ON CREATION
# --------------------------------------------------

def test_creation_has_no_suggestion_by_default(client):
    """Without the flag nothing runs: FakeLLM stays untouched."""

    response = post_ticket(client, 940)

    assert response.status_code == 201
    assert response.json().get("ai_suggestion") is None

    payload = client.get(
        "/tickets/940",
        headers=auth_headers(client)
    ).json()

    assert payload["ai_suggestion"] is None


def test_auto_triage_runs_after_creation(client):

    enable_auto_triage(client)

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

    response = post_ticket(client, 941)

    assert response.status_code == 201

    # Queued synchronously: the response already advertises
    # that a suggestion is on its way.
    assert response.json()["ai_suggestion"]["state"] == (
        "pending"
    )

    headers = auth_headers(client)

    payload = client.get(
        "/tickets/941",
        headers=headers
    ).json()

    suggestion = payload["ai_suggestion"]

    assert suggestion["state"] == "ready"
    assert suggestion["priority"] == "Urgent"
    assert suggestion["status"] == "Open"
    assert suggestion["department"] == "Billing"
    assert suggestion["confidence"] == 0.95
    assert suggestion["model"] == "fake-model"
    assert suggestion["suggested_at"]

    # The automatic call is audited like any other.
    runs = client.get(
        "/ai/runs?operation=auto_triage",
        headers=headers
    ).json()

    assert runs["count"] == 1
    assert runs["items"][0]["success"] is True
    assert runs["items"][0]["ticket_id"] == 941


def test_auto_triage_failure_keeps_ticket_and_flags_error(
    client
):

    enable_auto_triage(client)

    install_fake_llm(
        client,
        [
            LLMRequestError(
                "Model provider error (HTTP 429)"
            )
        ]
    )

    response = post_ticket(client, 942)

    # Ticket creation must never fail because of the model.
    assert response.status_code == 201

    headers = auth_headers(client)

    payload = client.get(
        "/tickets/942",
        headers=headers
    ).json()

    assert payload["ai_suggestion"]["state"] == "error"

    runs = client.get(
        "/ai/runs?operation=auto_triage",
        headers=headers
    ).json()

    assert runs["count"] == 1
    assert runs["items"][0]["success"] is False
    assert "HTTP 429" in runs["items"][0]["error"]


def test_auto_triage_skipped_when_rate_limit_exhausted(
    client
):

    enable_auto_triage(client)

    # The creator has one request per minute and already
    # spent it, so the background triage must not call out.
    limiter = SlidingWindowRateLimiter(
        max_requests=1,
        window_seconds=60.0
    )
    limiter.check("user:1")
    client.app.state.ai_limiter = limiter

    install_fake_llm(client, [])

    response = post_ticket(client, 943)

    assert response.status_code == 201

    payload = client.get(
        "/tickets/943",
        headers=auth_headers(client)
    ).json()

    assert payload["ai_suggestion"] is None


# --------------------------------------------------
# APPLYING AND DISMISSING SUGGESTIONS
# --------------------------------------------------

def test_manual_update_clears_stored_suggestion(client):

    enable_auto_triage(client)

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=json.dumps(TRIAGE_DECISION),
                model="fake-model"
            )
        ]
    )

    post_ticket(client, 944)

    headers = auth_headers(client)

    payload = client.get(
        "/tickets/944",
        headers=headers
    ).json()

    assert payload["ai_suggestion"]["state"] == "ready"

    response = client.patch(
        "/tickets/944/priority",
        json={"priority": "High"},
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["ai_suggestion"] is None

    payload = client.get(
        "/tickets/944",
        headers=headers
    ).json()

    assert payload["ai_suggestion"] is None


def test_dismiss_suggestion_endpoint(client):

    enable_auto_triage(client)

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=json.dumps(TRIAGE_DECISION),
                model="fake-model"
            )
        ]
    )

    post_ticket(client, 945)

    headers = auth_headers(client)

    response = client.delete(
        "/tickets/945/ai/suggestion",
        headers=headers
    )

    assert response.status_code == 204

    payload = client.get(
        "/tickets/945",
        headers=headers
    ).json()

    assert payload["ai_suggestion"] is None


def test_dismiss_suggestion_unknown_ticket_returns_404(
    client
):

    response = client.delete(
        "/tickets/999999/ai/suggestion",
        headers=auth_headers(client)
    )

    assert response.status_code == 404


def test_dismiss_suggestion_forbidden_for_customers(client):

    create_customer_account(
        client,
        customer_id=705,
        user_id=705
    )

    headers = auth_headers_as(
        client,
        "customer705@example.com",
        "CustomerPassword123!"
    )

    response = client.delete(
        "/tickets/946/ai/suggestion",
        headers=headers
    )

    assert response.status_code == 403


# --------------------------------------------------
# FOLLOW-UP WATCHER
# --------------------------------------------------

def test_watcher_drafts_follow_up_for_stale_ticket(client):

    post_ticket(client, 950)
    backdate_ticket(client, 950)

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=(
                    "We are still working on your request. "
                    "Expect an update within 24 hours."
                ),
                model="fake-model",
                input_tokens=60,
                output_tokens=20
            )
        ]
    )

    stats = make_watcher(client, stale_hours=24).scan_once()

    assert stats["candidates"] == 1
    assert stats["drafted"] == 1

    headers = auth_headers(client)

    response = client.get("/ai/follow-ups", headers=headers)

    assert response.status_code == 200

    items = response.json()["items"]

    assert len(items) == 1
    assert items[0]["ticket_id"] == 950
    assert items[0]["state"] == "ready"
    assert items[0]["model"] == "fake-model"
    assert "still working" in items[0]["content"]
    assert items[0]["subject"] == "Test Ticket 950"

    runs = client.get(
        "/ai/runs?operation=follow_up",
        headers=headers
    ).json()

    assert runs["count"] == 1
    assert runs["items"][0]["success"] is True
    assert runs["items"][0]["user_id"] is None


def test_watcher_never_drafts_twice(client):

    post_ticket(client, 951)
    backdate_ticket(client, 951)

    install_fake_llm(
        client,
        [
            LLMResponse(
                content="First and only draft.",
                model="fake-model"
            )
        ]
    )

    watcher = make_watcher(client, stale_hours=24)

    assert watcher.scan_once()["drafted"] == 1

    # No scripted responses left: any second model call
    # would raise, so candidates must be zero.
    install_fake_llm(client, [])

    stats = watcher.scan_once()

    assert stats == {
        "candidates": 0,
        "queued": 0,
        "drafted": 0,
        "errors": 0
    }


def test_watcher_ignores_closed_tickets(client):

    post_ticket(client, 952)

    headers = auth_headers(client)

    client.patch(
        "/tickets/952/status",
        json={"status": "Closed"},
        headers=headers
    )

    backdate_ticket(client, 952)

    install_fake_llm(client, [])

    stats = make_watcher(client, stale_hours=24).scan_once()

    assert stats["candidates"] == 0


def test_watcher_ignores_fresh_tickets(client):

    post_ticket(client, 953)

    install_fake_llm(client, [])

    stats = make_watcher(client, stale_hours=24).scan_once()

    assert stats["candidates"] == 0


def test_watcher_respects_max_per_tick(client):

    for ticket_id in (954, 955, 956):
        post_ticket(client, ticket_id)
        backdate_ticket(client, ticket_id)

    install_fake_llm(
        client,
        [
            LLMResponse(content="Draft A.", model="fake-model"),
            LLMResponse(content="Draft B.", model="fake-model")
        ]
    )

    watcher = make_watcher(
        client,
        stale_hours=24,
        max_per_tick=2
    )

    first = watcher.scan_once()

    assert first["candidates"] == 2
    assert first["drafted"] == 2

    install_fake_llm(
        client,
        [
            LLMResponse(content="Draft C.", model="fake-model")
        ]
    )

    second = watcher.scan_once()

    assert second["candidates"] == 1
    assert second["drafted"] == 1

    response = client.get(
        "/ai/follow-ups",
        headers=auth_headers(client)
    )

    assert response.json()["count"] == 3


def test_watcher_failure_is_recorded_not_raised(client):

    post_ticket(client, 957)
    backdate_ticket(client, 957)

    install_fake_llm(
        client,
        [
            LLMRequestError(
                "Model provider error (HTTP 429)"
            )
        ]
    )

    stats = make_watcher(client, stale_hours=24).scan_once()

    assert stats["errors"] == 1

    items = client.get(
        "/ai/follow-ups",
        headers=auth_headers(client)
    ).json()["items"]

    assert items[0]["state"] == "error"
    assert "HTTP 429" in items[0]["error"]

    runs = client.get(
        "/ai/runs?operation=follow_up",
        headers=auth_headers(client)
    ).json()

    assert runs["items"][0]["success"] is False


# --------------------------------------------------
# FOLLOW-UP ENDPOINT AUTHORIZATION
# --------------------------------------------------

def test_follow_ups_requires_token(client):

    response = client.get("/ai/follow-ups")

    assert response.status_code == 401


def test_follow_ups_forbidden_for_customers(client):

    create_customer_account(
        client,
        customer_id=706,
        user_id=706
    )

    headers = auth_headers_as(
        client,
        "customer706@example.com",
        "CustomerPassword123!"
    )

    response = client.get("/ai/follow-ups", headers=headers)

    assert response.status_code == 403


def test_follow_ups_forbidden_for_agents(client):

    from tests.test_api import create_agent_account

    create_agent_account(
        client,
        agent_id=707,
        user_id=707
    )

    headers = auth_headers_as(
        client,
        "agent707@novastore.com",
        "AgentPassword123!"
    )

    response = client.get("/ai/follow-ups", headers=headers)

    assert response.status_code == 403
