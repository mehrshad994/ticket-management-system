
import json

import pytest

from ai.rate_limit import (
    SlidingWindowRateLimiter,
    default_limiter
)

from storage.sqlite_ai_run_repository import (
    SQLiteAIRunRepository
)

from tests.test_api import (
    client,
    auth_headers,
    auth_headers_as,
    post_ticket,
    create_agent_account
)

from tests.test_ai_routes import (
    FakeLLM,
    TRIAGE_DECISION,
    install_fake_llm
)

from ai.client import LLMResponse

from utils.exceptions import LLMRequestError


# --------------------------------------------------
# REPOSITORY
# --------------------------------------------------

def make_repo(tmp_path):

    return SQLiteAIRunRepository(
        file_path=tmp_path / "runs.db"
    )


def test_repository_record_and_list(tmp_path):

    repository = make_repo(tmp_path)

    run_id = repository.record({
        "operation": "triage",
        "ticket_id": 7,
        "user_id": 1,
        "model": "some-model",
        "success": True,
        "input_tokens": 10,
        "output_tokens": 5,
        "latency_ms": 120
    })

    runs = repository.list_runs()

    assert len(runs) == 1

    run = runs[0]

    assert run["run_id"] == run_id
    assert run["operation"] == "triage"
    assert run["ticket_id"] == 7
    assert run["success"] == 1
    assert run["input_tokens"] == 10
    assert run["latency_ms"] == 120
    assert run["created_at"]


def test_repository_filters(tmp_path):

    repository = make_repo(tmp_path)

    repository.record({
        "operation": "triage",
        "ticket_id": 1,
        "success": True
    })

    repository.record({
        "operation": "draft_reply",
        "ticket_id": 2,
        "success": False,
        "error": "boom"
    })

    assert len(repository.list_runs()) == 2

    by_operation = repository.list_runs(
        operation="triage"
    )

    assert len(by_operation) == 1
    assert by_operation[0]["operation"] == "triage"

    by_ticket = repository.list_runs(ticket_id=2)

    assert len(by_ticket) == 1
    assert by_ticket[0]["success"] == 0
    assert by_ticket[0]["error"] == "boom"


def test_repository_summary(tmp_path):

    repository = make_repo(tmp_path)

    repository.record({
        "operation": "triage",
        "success": True,
        "input_tokens": 100,
        "output_tokens": 20,
        "latency_ms": 100
    })

    repository.record({
        "operation": "triage",
        "success": False,
        "error": "HTTP 429",
        "latency_ms": 300
    })

    repository.record({
        "operation": "draft_reply",
        "success": True,
        "input_tokens": 50,
        "output_tokens": 10,
        "latency_ms": 200
    })

    summary = repository.summary()

    assert summary["total_runs"] == 3
    assert summary["total_errors"] == 1
    assert summary["total_input_tokens"] == 150
    assert summary["total_output_tokens"] == 30

    triage = summary["operations"]["triage"]

    assert triage["runs"] == 2
    assert triage["successes"] == 1
    assert triage["errors"] == 1
    assert triage["avg_latency_ms"] == 200

    assert summary["operations"]["draft_reply"]["runs"] == 1


def test_repository_rejects_bad_entries(tmp_path):

    repository = make_repo(tmp_path)

    with pytest.raises(ValueError, match="operation"):
        repository.record({"success": True})

    with pytest.raises(ValueError, match="success"):
        repository.record({"operation": "triage"})

    with pytest.raises(ValueError, match="limit"):
        repository.list_runs(limit=0)


# --------------------------------------------------
# RATE LIMITER
# --------------------------------------------------

def test_limiter_allows_up_to_max():

    now = [0.0]

    limiter = SlidingWindowRateLimiter(
        max_requests=2,
        window_seconds=10,
        clock=lambda: now[0]
    )

    assert limiter.check("user:1") == (True, 0)
    assert limiter.check("user:1") == (True, 0)

    allowed, retry_after = limiter.check("user:1")

    assert allowed is False
    assert retry_after >= 1


def test_limiter_window_slides():

    now = [0.0]

    limiter = SlidingWindowRateLimiter(
        max_requests=1,
        window_seconds=10,
        clock=lambda: now[0]
    )

    assert limiter.check("user:1")[0] is True
    assert limiter.check("user:1")[0] is False

    now[0] = 11.0

    assert limiter.check("user:1")[0] is True


def test_limiter_isolates_keys():

    limiter = SlidingWindowRateLimiter(
        max_requests=1,
        window_seconds=60
    )

    assert limiter.check("user:1")[0] is True
    assert limiter.check("user:1")[0] is False

    # Another user still has their own budget.
    assert limiter.check("user:2")[0] is True


def test_limiter_rejects_bad_input():

    with pytest.raises(ValueError, match="max_requests"):
        SlidingWindowRateLimiter(max_requests=0)

    limiter = SlidingWindowRateLimiter()

    with pytest.raises(ValueError, match="key"):
        limiter.check("")


def test_default_limiter_reads_environment(monkeypatch):

    monkeypatch.setenv("AI_RATE_LIMIT_REQUESTS", "5")
    monkeypatch.setenv(
        "AI_RATE_LIMIT_WINDOW_SECONDS", "30"
    )

    limiter = default_limiter()

    assert limiter.max_requests == 5
    assert limiter.window_seconds == 30.0


# --------------------------------------------------
# API: AI RUN LOG
# --------------------------------------------------

def test_triage_success_is_recorded(client):

    post_ticket(client, 940)

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=json.dumps(TRIAGE_DECISION),
                model="fake-model",
                input_tokens=11,
                output_tokens=7
            )
        ]
    )

    response = client.post(
        "/tickets/940/ai/triage",
        headers=auth_headers(client)
    )

    assert response.status_code == 200

    runs = client.app.state.ai_run_repository.list_runs()

    assert len(runs) == 1

    run = runs[0]

    assert run["operation"] == "triage"
    assert run["success"] == 1
    assert run["ticket_id"] == 940
    assert run["model"] == "fake-model"
    assert run["input_tokens"] == 11
    assert run["latency_ms"] >= 0


def test_triage_failure_is_recorded(client):

    post_ticket(client, 941)

    install_fake_llm(
        client,
        [
            LLMRequestError(
                "Model provider error (HTTP 429)"
            )
        ]
    )

    response = client.post(
        "/tickets/941/ai/triage",
        headers=auth_headers(client)
    )

    assert response.status_code == 502

    runs = client.app.state.ai_run_repository.list_runs()

    assert len(runs) == 1
    assert runs[0]["success"] == 0
    assert "429" in runs[0]["error"]


def test_assistant_run_records_steps_and_tools(client):

    from ai.client import ToolCall

    post_ticket(client, 942)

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
                        arguments={"ticket_id": 942}
                    )
                ]
            ),
            LLMResponse(
                content="Done.",
                model="fake-model",
                input_tokens=40,
                output_tokens=10
            )
        ]
    )

    response = client.post(
        "/tickets/942/ai/assistant",
        json={"instruction": "Summarize it."},
        headers=auth_headers(client)
    )

    assert response.status_code == 200

    runs = client.app.state.ai_run_repository.list_runs()

    assert len(runs) == 1
    assert runs[0]["operation"] == "assistant"
    assert runs[0]["steps"] == 2
    assert runs[0]["tool_calls"] == 1


def test_get_ai_runs_requires_admin(client):

    post_ticket(client, 943)

    # No token at all.
    assert client.get("/ai/runs").status_code == 401

    # Agents are not allowed to see the audit log.
    create_agent_account(
        client,
        agent_id=703,
        user_id=703
    )

    agent_headers = auth_headers_as(
        client,
        "agent703@novastore.com",
        "AgentPassword123!"
    )

    assert client.get(
        "/ai/runs",
        headers=agent_headers
    ).status_code == 403

    response = client.get(
        "/ai/runs",
        headers=auth_headers(client)
    )

    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_get_ai_runs_and_summary_as_admin(client):

    post_ticket(client, 944)

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=json.dumps(TRIAGE_DECISION),
                model="fake-model",
                input_tokens=30,
                output_tokens=15
            )
        ]
    )

    client.post(
        "/tickets/944/ai/triage",
        headers=auth_headers(client)
    )

    headers = auth_headers(client)

    response = client.get(
        "/ai/runs?operation=triage",
        headers=headers
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["count"] == 1
    assert payload["items"][0]["operation"] == "triage"
    assert payload["items"][0]["success"] is True

    summary = client.get(
        "/ai/runs/summary",
        headers=headers
    ).json()

    assert summary["total_runs"] == 1
    assert summary["total_input_tokens"] == 30
    assert summary["operations"]["triage"]["runs"] == 1


# --------------------------------------------------
# API: RATE LIMIT
# --------------------------------------------------

def test_ai_endpoints_enforce_rate_limit(client):

    from ai.rate_limit import SlidingWindowRateLimiter

    post_ticket(client, 945)

    client.app.state.ai_limiter = SlidingWindowRateLimiter(
        max_requests=1,
        window_seconds=60
    )

    install_fake_llm(
        client,
        [
            LLMResponse(
                content=json.dumps(TRIAGE_DECISION),
                model="fake-model"
            )
        ]
    )

    headers = auth_headers(client)

    first = client.post(
        "/tickets/945/ai/triage",
        headers=headers
    )

    assert first.status_code == 200

    second = client.post(
        "/tickets/945/ai/triage",
        headers=headers
    )

    assert second.status_code == 429
    assert "Retry-After" in second.headers
    assert "rate limit" in second.json()["detail"].lower()

    # The blocked attempt never reached the model.
    assert len(client.app.state.llm_client.calls) == 1
