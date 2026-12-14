
import logging

import pytest

from fastapi.testclient import TestClient

import api.main as api_main

from models.enums import TicketStatus, UserRole
from models.user import User
from models.customer import Customer
from models.support_agent import SupportAgent

from services.password_service import PasswordService


TEST_SECRET_KEY = (
    "test-secret-key-that-is-at-least-32-bytes-long"
)

TEST_EMAIL = "admin@novastore.com"
TEST_PASSWORD = "SecurePassword123!"


class FakeLLM:
    """Stands in for the real model in API tests.

    The client fixture installs one by default so the suite
    never depends on a real API key being configured.
    """

    model = "fake-model"

    def __init__(self, responses=None):

        self._responses = list(responses or [])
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


@pytest.fixture
def client(tmp_path, monkeypatch):

    settings = {
        "storage": {
            "file_path": str(
                tmp_path / "tickets.db"
            )
        },
        "logging": {
            "file_path": str(
                tmp_path / "novastore.log"
            ),
            "level": "INFO",
            "max_bytes": 1048576,
            "backup_count": 3
        },
        "auth": {
            "secret_key": TEST_SECRET_KEY,
            "algorithm": "HS256",
            "access_token_expire_minutes": 30,
            "issuer": "novastore"
        }
    }

    monkeypatch.setattr(
        api_main,
        "load_settings",
        lambda: settings
    )

    monkeypatch.setattr(
        api_main,
        "setup_logger",
        lambda logging_settings: logging.getLogger(
            "novastore-test"
        )
    )

    # The autonomous AI layer (background triage + follow-up
    # watcher) is off by default in tests; tests that cover
    # it switch it on explicitly.
    monkeypatch.setenv("AI_WATCHER_ENABLED", "false")

    with TestClient(api_main.app) as test_client:

        # Default stand-in: the suite must pass with no
        # .env and no API key (as in CI). Tests that need a
        # model call install their own scripted responses.
        test_client.app.state.llm_client = FakeLLM()
        test_client.app.state.ai_auto_triage = False
        test_client.app.state.ai_auto_reply = False

        password_service = test_client.app.state.password_service

        admin = User(
            user_id=1,
            full_name="Test Admin",
            email=TEST_EMAIL,
            password_hash=password_service.hash_password(
                TEST_PASSWORD
            ),
            role=UserRole.ADMIN
        )

        test_client.app.state.user_repository.add(admin)

        yield test_client


# --------------------------------------------------
# AUTHENTICATION HELPERS
# --------------------------------------------------

def login(client):

    return login_as(
        client,
        TEST_EMAIL,
        TEST_PASSWORD
    )


def login_as(client, email, password):

    response = client.post(
        "/auth/login",
        json={
            "email": email,
            "password": password
        }
    )

    assert response.status_code == 200

    return response.json()


def auth_headers(client):

    result = login(client)

    return {
        "Authorization": (
            f"Bearer {result['access_token']}"
        )
    }


def auth_headers_as(client, email, password):

    result = login_as(
        client,
        email,
        password
    )

    return {
        "Authorization": (
            f"Bearer {result['access_token']}"
        )
    }


# --------------------------------------------------
# TEST DATA
# --------------------------------------------------

def create_customer(client, customer_id):

    customer = Customer(
        customer_id=customer_id,
        full_name=f"Customer {customer_id}",
        email=f"customer{customer_id}@example.com"
    )

    return client.app.state.storage.add_customer(
        customer
    )


def create_ticket_payload(
    ticket_id,
    priority="Medium",
    customer_id=None
):

    if customer_id is None:
        customer_id = ticket_id + 1000

    return {
        "ticket_id": ticket_id,
        "customer_id": customer_id,
        "subject": f"Test Ticket {ticket_id}",
        "description": f"Description for ticket {ticket_id}",
        "priority": priority
    }


def post_ticket(
    client,
    ticket_id,
    priority="Medium",
    customer_id=None,
    headers=None
):

    if customer_id is None:
        customer_id = ticket_id + 1000

    create_customer(
        client,
        customer_id
    )

    if headers is None:
        headers = auth_headers(client)

    return client.post(
        "/tickets/",
        json=create_ticket_payload(
            ticket_id,
            priority,
            customer_id
        ),
        headers=headers
    )


def create_agent_account(
    client,
    agent_id,
    user_id,
    is_active=True
):

    agent = SupportAgent(
        agent_id=agent_id,
        full_name=f"Agent {agent_id}",
        email=f"agent{agent_id}@novastore.com",
        department="Support"
    )

    client.app.state.storage.add_support_agent(
        agent
    )

    password_service = client.app.state.password_service

    agent_user = User(
        user_id=user_id,
        full_name=f"Agent {agent_id}",
        email=f"agent{agent_id}@novastore.com",
        password_hash=password_service.hash_password(
            "AgentPassword123!"
        ),
        role=UserRole.AGENT,
        is_active=is_active,
        agent_id=agent_id
    )

    client.app.state.user_repository.add(
        agent_user
    )

    return agent


def create_customer_account(
    client,
    customer_id,
    user_id
):

    customer = Customer(
        customer_id=customer_id,
        full_name=f"Customer {customer_id}",
        email=f"customer{customer_id}@example.com"
    )

    client.app.state.storage.add_customer(
        customer
    )

    password_service = client.app.state.password_service

    customer_user = User(
        user_id=user_id,
        full_name=f"Customer {customer_id}",
        email=f"customer{customer_id}@example.com",
        password_hash=password_service.hash_password(
            "CustomerPassword123!"
        ),
        role=UserRole.CUSTOMER,
        customer_id=customer_id
    )

    client.app.state.user_repository.add(
        customer_user
    )

    return customer
# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

def test_health_check(client):

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


# --------------------------------------------------
# AUTHENTICATION TESTS
# --------------------------------------------------

def test_successful_login(client):

    response = client.post(
        "/auth/login",
        json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 1800

    assert data["user"]["user_id"] == 1
    assert data["user"]["role"] == "Admin"

    assert "access_token" in data
    assert "password_hash" not in data["user"]


def test_login_with_wrong_password(client):

    response = client.post(
        "/auth/login",
        json={
            "email": TEST_EMAIL,
            "password": "WrongPassword123!"
        }
    )

    assert response.status_code == 401


def test_login_with_unknown_email(client):

    response = client.post(
        "/auth/login",
        json={
            "email": "unknown@novastore.com",
            "password": TEST_PASSWORD
        }
    )

    assert response.status_code == 401


def test_get_current_user(client):

    headers = auth_headers(client)

    response = client.get(
        "/auth/me",
        headers=headers
    )

    assert response.status_code == 200

    data = response.json()

    assert data["user_id"] == 1
    assert data["email"] == TEST_EMAIL
    assert data["role"] == "Admin"
    assert data["is_active"] is True


def test_current_user_requires_token(client):

    response = client.get("/auth/me")

    assert response.status_code == 401


# --------------------------------------------------
# AUTHORIZATION REQUIREMENT
# --------------------------------------------------

def test_ticket_endpoint_requires_token(client):

    response = client.get("/tickets/")

    assert response.status_code == 401


def test_ticket_endpoint_rejects_invalid_token(client):

    response = client.get(
        "/tickets/",
        headers={
            "Authorization": "Bearer invalid-token"
        }
    )

    assert response.status_code == 401


# --------------------------------------------------
# TICKET CREATE
# --------------------------------------------------

def test_create_ticket(client):

    response = post_ticket(
        client,
        1001
    )

    assert response.status_code == 201

    data = response.json()

    assert data["ticket_id"] == 1001
    assert data["subject"] == "Test Ticket 1001"
    assert data["status"] == "Open"
    assert data["customer"]["customer_id"] == 2001


def test_create_ticket_with_unknown_customer(client):

    response = client.post(
        "/tickets/",
        json=create_ticket_payload(
            1201,
            customer_id=99999
        ),
        headers=auth_headers(client)
    )

    assert response.status_code == 404


def test_create_ticket_requires_customer_id(client):

    payload = {
        "ticket_id": 1202,
        "subject": "Test Ticket",
        "description": "Test description",
        "priority": "Medium"
    }

    response = client.post(
        "/tickets/",
        json=payload,
        headers=auth_headers(client)
    )

    assert response.status_code == 422


def test_customer_cannot_create_ticket_for_another_customer(client):

    own_customer = Customer(
        customer_id=3001,
        full_name="Test Customer",
        email="testcustomer@example.com"
    )

    client.app.state.storage.add_customer(
        own_customer
    )

    password_service = client.app.state.password_service

    customer_user = User(
        user_id=2,
        full_name="Test Customer",
        email="testcustomer@example.com",
        password_hash=password_service.hash_password(
            "CustomerPassword123!"
        ),
        role=UserRole.CUSTOMER,
        customer_id=3001
    )

    client.app.state.user_repository.add(
        customer_user
    )

    headers = auth_headers_as(
        client,
        "testcustomer@example.com",
        "CustomerPassword123!"
    )

    response = client.post(
        "/tickets/",
        json=create_ticket_payload(
            1203,
            customer_id=3002
        ),
        headers=headers
    )

    assert response.status_code == 403


# --------------------------------------------------
# GET TICKET
# --------------------------------------------------

def test_get_ticket(client):

    headers = auth_headers(client)

    post_ticket(
        client,
        1002,
        headers=headers
    )

    response = client.get(
        "/tickets/1002",
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["ticket_id"] == 1002

# --------------------------------------------------
# CUSTOMER OWNERSHIP SECURITY
# --------------------------------------------------


def test_customer_only_sees_own_tickets(client):

    create_customer_account(
        client,
        customer_id=3001,
        user_id=2
    )

    create_customer_account(
        client,
        customer_id=3002,
        user_id=3
    )

    admin_headers = auth_headers(client)

    own_ticket_response = post_ticket(
        client,
        ticket_id=1401,
        customer_id=3001,
        headers=admin_headers
    )

    other_ticket_response = post_ticket(
        client,
        ticket_id=1402,
        customer_id=3002,
        headers=admin_headers
    )

    assert own_ticket_response.status_code == 201
    assert other_ticket_response.status_code == 201

    customer_headers = auth_headers_as(
        client,
        "customer3001@example.com",
        "CustomerPassword123!"
    )

    response = client.get(
        "/tickets/",
        headers=customer_headers
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1

    returned_ids = [
        item["ticket_id"]
        for item in data["items"]
    ]

    assert returned_ids == [1401]

    inaccessible_response = client.get(
        "/tickets/1402",
        headers=customer_headers
    )

    assert inaccessible_response.status_code == 404


# --------------------------------------------------
# AGENT OWNERSHIP SECURITY
# --------------------------------------------------

def test_agent_only_sees_assigned_tickets(client):

    admin_headers = auth_headers(client)

    create_agent_account(
        client,
        agent_id=501,
        user_id=2
    )

    create_agent_account(
        client,
        agent_id=502,
        user_id=3
    )

    first_ticket = post_ticket(
        client,
        ticket_id=1501,
        headers=admin_headers
    )

    second_ticket = post_ticket(
        client,
        ticket_id=1502,
        headers=admin_headers
    )

    assert first_ticket.status_code == 201
    assert second_ticket.status_code == 201

    first_assignment = client.put(
        "/tickets/1501/agent",
        json={"agent_id": 501},
        headers=admin_headers
    )

    second_assignment = client.put(
        "/tickets/1502/agent",
        json={"agent_id": 502},
        headers=admin_headers
    )

    assert first_assignment.status_code == 200
    assert second_assignment.status_code == 200

    agent_headers = auth_headers_as(
        client,
        "agent501@novastore.com",
        "AgentPassword123!"
    )

    response = client.get(
        "/tickets/",
        headers=agent_headers
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1

    returned_ids = [
        item["ticket_id"]
        for item in data["items"]
    ]

    assert returned_ids == [1501]

    inaccessible_response = client.get(
        "/tickets/1502",
        headers=agent_headers
    )

    assert inaccessible_response.status_code == 404


def test_agent_cannot_update_another_agents_ticket(client):

    admin_headers = auth_headers(client)

    create_agent_account(
        client,
        agent_id=503,
        user_id=2
    )

    create_agent_account(
        client,
        agent_id=504,
        user_id=3
    )

    ticket_response = post_ticket(
        client,
        ticket_id=1503,
        headers=admin_headers
    )

    assert ticket_response.status_code == 201

    assignment_response = client.put(
        "/tickets/1503/agent",
        json={"agent_id": 504},
        headers=admin_headers
    )

    assert assignment_response.status_code == 200

    first_agent_headers = auth_headers_as(
        client,
        "agent503@novastore.com",
        "AgentPassword123!"
    )

    status_response = client.patch(
        "/tickets/1503/status",
        json={
            "status": TicketStatus.IN_PROGRESS.value
        },
        headers=first_agent_headers
    )

    assert status_response.status_code == 404

    priority_response = client.patch(
        "/tickets/1503/priority",
        json={
            "priority": "Urgent"
        },
        headers=first_agent_headers
    )

    assert priority_response.status_code == 404

# --------------------------------------------------
# CUSTOMER ROLE RESTRICTIONS
# --------------------------------------------------


def test_customer_cannot_update_ticket(client):

    create_customer_account(
        client,
        customer_id=3003,
        user_id=2
    )

    admin_headers = auth_headers(client)

    ticket_response = post_ticket(
        client,
        ticket_id=1601,
        customer_id=3003,
        headers=admin_headers
    )

    assert ticket_response.status_code == 201

    customer_headers = auth_headers_as(
        client,
        "customer3003@example.com",
        "CustomerPassword123!"
    )

    status_response = client.patch(
        "/tickets/1601/status",
        json={
            "status": TicketStatus.IN_PROGRESS.value
        },
        headers=customer_headers
    )

    assert status_response.status_code == 403

    priority_response = client.patch(
        "/tickets/1601/priority",
        json={
            "priority": "Urgent"
        },
        headers=customer_headers
    )

    assert priority_response.status_code == 403
# --------------------------------------------------
# TICKET PAGINATION
# --------------------------------------------------

def test_ticket_pagination(client):

    headers = auth_headers(client)

    for ticket_id in [1003, 1004, 1005]:

        post_ticket(
            client,
            ticket_id,
            headers=headers
        )

    response = client.get(
        "/tickets/",
        params={
            "page": 1,
            "page_size": 2,
            "sort_by": "ticket_id",
            "sort_order": "desc"
        },
        headers=headers
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 3
    assert data["page"] == 1
    assert data["page_size"] == 2
    assert data["total_pages"] == 2

    returned_ids = [
        item["ticket_id"]
        for item in data["items"]
    ]

    assert returned_ids == [1005, 1004]


# --------------------------------------------------
# TICKET FILTERING
# --------------------------------------------------

def test_ticket_filtering(client):

    headers = auth_headers(client)

    post_ticket(
        client,
        1006,
        priority="Urgent",
        headers=headers
    )

    post_ticket(
        client,
        1007,
        priority="Low",
        headers=headers
    )

    response = client.get(
        "/tickets/",
        params={
            "priority": "Urgent"
        },
        headers=headers
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1
    assert data["items"][0]["ticket_id"] == 1006


# --------------------------------------------------
# UPDATE TICKET STATUS
# --------------------------------------------------

def test_update_ticket_status(client):

    headers = auth_headers(client)

    post_ticket(
        client,
        1008,
        headers=headers
    )

    response = client.patch(
        "/tickets/1008/status",
        json={
            "status": TicketStatus.IN_PROGRESS.value
        },
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["status"] == "In Progress"


# --------------------------------------------------
# AGENT ASSIGNMENT
# --------------------------------------------------

def test_assign_active_agent(client):

    headers = auth_headers(client)

    post_ticket(
        client,
        1301,
        headers=headers
    )

    create_agent_account(
        client,
        agent_id=501,
        user_id=2
    )

    response = client.put(
        "/tickets/1301/agent",
        json={
            "agent_id": 501
        },
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["assigned_agent"]["agent_id"] == 501


def test_cannot_assign_agent_without_active_user_account(client):

    headers = auth_headers(client)

    post_ticket(
        client,
        1302,
        headers=headers
    )

    agent = SupportAgent(
        agent_id=502,
        full_name="Unregistered Agent",
        email="unregistered@example.com",
        department="Support"
    )

    client.app.state.storage.add_support_agent(
        agent
    )

    response = client.put(
        "/tickets/1302/agent",
        json={
            "agent_id": 502
        },
        headers=headers
    )

    assert response.status_code == 404


def test_cannot_assign_inactive_agent(client):

    headers = auth_headers(client)

    post_ticket(
        client,
        1303,
        headers=headers
    )

    create_agent_account(
        client,
        agent_id=503,
        user_id=2,
        is_active=False
    )

    response = client.put(
        "/tickets/1303/agent",
        json={
            "agent_id": 503
        },
        headers=headers
    )

    assert response.status_code == 404


# --------------------------------------------------
# PAGINATION VALIDATION
# --------------------------------------------------

def test_invalid_page_size(client):

    response = client.get(
        "/tickets/",
        params={
            "page_size": 101
        },
        headers=auth_headers(client)
    )

    assert response.status_code == 422


# --------------------------------------------------
# TICKET NOT FOUND
# --------------------------------------------------

def test_ticket_not_found(client):

    response = client.get(
        "/tickets/999999",
        headers=auth_headers(client)
    )

    assert response.status_code == 404


# --------------------------------------------------
# TICKET SORTING
# --------------------------------------------------

def test_ticket_sorting_by_priority(client):

    headers = auth_headers(client)

    post_ticket(
        client,
        1101,
        priority="Low",
        headers=headers
    )

    post_ticket(
        client,
        1102,
        priority="Urgent",
        headers=headers
    )

    post_ticket(
        client,
        1103,
        priority="High",
        headers=headers
    )

    response = client.get(
        "/tickets/",
        params={
            "sort_by": "priority",
            "sort_order": "desc"
        },
        headers=headers
    )

    assert response.status_code == 200

    data = response.json()

    returned_ids = [
        item["ticket_id"]
        for item in data["items"]
    ]

    assert returned_ids == [1102, 1103, 1101]


# --------------------------------------------------
# SORT VALIDATION
# --------------------------------------------------

def test_invalid_sort_order(client):

    response = client.get(
        "/tickets/",
        params={
            "sort_order": "random"
        },
        headers=auth_headers(client)
    )

    assert response.status_code == 422


# --------------------------------------------------
# SORT BY CREATION TIME (NEWEST FIRST)
# --------------------------------------------------

def test_sort_by_created_at_puts_newest_first(client):

    headers = auth_headers(client)

    for ticket_id in (1701, 1702, 1703, 1704):
        post_ticket(client, ticket_id, headers=headers)

    # Timestamps deliberately disagree with the ID order,
    # and 1704 predates the column, so it has no date.
    storage = client.app.state.storage

    timestamps = {
        1701: "2026-01-03 10:00:00",
        1702: "2026-01-01 10:00:00",
        1703: "2026-01-02 10:00:00",
        1704: ""
    }

    with storage._connect() as connection:

        for ticket_id, created_at in timestamps.items():
            connection.execute(
                "UPDATE tickets "
                "SET created_at = ? "
                "WHERE ticket_id = ?",
                (created_at, ticket_id)
            )

    response = client.get(
        "/tickets/",
        params={
            "sort_by": "created_at",
            "sort_order": "desc"
        },
        headers=headers
    )

    assert response.status_code == 200

    data = response.json()

    # Newest first; the row without a date sorts last.
    assert [
        item["ticket_id"]
        for item in data["items"]
    ] == [1701, 1703, 1702, 1704]

    assert (
        data["items"][0]["created_at"]
        == "2026-01-03 10:00:00"
    )
    assert data["items"][3]["created_at"] is None


def test_invalid_sort_field_is_rejected(client):

    response = client.get(
        "/tickets/",
        params={
            "sort_by": "created"
        },
        headers=auth_headers(client)
    )

    assert response.status_code == 422
