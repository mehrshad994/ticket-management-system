
"""Tests for the in-ticket conversation thread.

A customer answers inside the same ticket instead of
opening a new one, and an answered ticket moves back to
the "new" bucket until the team replies again. The suite
stays hermetic: no network, no API key.
"""

from storage.sqlite_storage import SQLiteStorage

from models.customer import Customer

from tests.test_api import (
    client,
    auth_headers,
    auth_headers_as,
    post_ticket,
    create_customer_account
)


def set_status(client, ticket_id, status, headers):

    return client.patch(
        f"/tickets/{ticket_id}/status",
        json={"status": status},
        headers=headers
    )


def send_reply(client, ticket_id, content, headers):

    return client.post(
        f"/tickets/{ticket_id}/replies",
        json={"content": content},
        headers=headers
    )


def sign_in_as_customer(client, customer_id):

    create_customer_account(
        client,
        customer_id=customer_id,
        user_id=customer_id
    )

    return auth_headers_as(
        client,
        f"customer{customer_id}@example.com",
        "CustomerPassword123!"
    )


# --------------------------------------------------
# CUSTOMER CONTINUES THE CONVERSATION
# --------------------------------------------------

def test_customer_can_reply_inside_the_same_ticket(client):

    customer = sign_in_as_customer(client, 751)

    # The team creates the ticket for customer 751.
    post_ticket(client, 7401, customer_id=751)

    staff = auth_headers(client)

    assert send_reply(
        client, 7401, "Please reinstall the app.", staff
    ).status_code == 201

    # The customer answers in the same thread.
    response = client.post(
        "/tickets/7401/messages",
        json={"content": "Reinstalling did not help."},
        headers=customer
    )

    assert response.status_code == 201

    data = response.json()

    assert data["ok"] is True
    assert data["message"]["sender_role"] == "customer"
    assert data["message"]["content"] == (
        "Reinstalling did not help."
    )

    # The thread reads: team first, customer second.
    detail = client.get(
        "/tickets/7401",
        headers=customer
    ).json()

    assert [
        message["sender_role"]
        for message in detail["messages"]
    ] == ["staff", "customer"]

    # No new ticket was needed: still exactly one.
    listing = client.get(
        "/tickets/",
        headers=customer
    ).json()

    assert listing["total"] == 1


def test_customer_reply_moves_the_ticket_back_to_new(
    client
):

    customer = sign_in_as_customer(client, 761)
    staff = auth_headers(client)

    post_ticket(client, 7411, customer_id=761)

    send_reply(client, 7411, "First answer.", staff)

    buckets = client.get(
        "/tickets/",
        headers=staff
    ).json()["buckets"]

    assert buckets == {
        "new": 0,
        "working": 0,
        "replied": 1,
        "closed": 0
    }

    # The customer answers: the team owes a reply again.
    response = client.post(
        "/tickets/7411/messages",
        json={"content": "Still broken."},
        headers=customer
    )

    assert response.status_code == 201

    buckets = client.get(
        "/tickets/",
        headers=staff
    ).json()["buckets"]

    assert buckets["new"] == 1
    assert buckets["replied"] == 0

    new_ids = [
        item["ticket_id"]
        for item in client.get(
            "/tickets/?bucket=new",
            headers=staff
        ).json()["items"]
    ]

    assert new_ids == [7411]


def test_staff_reply_lands_in_the_thread(client):

    staff = auth_headers(client)

    post_ticket(client, 7461, headers=staff)

    send_reply(client, 7461, "Answer one.", staff)
    send_reply(client, 7461, "Answer two.", staff)

    detail = client.get(
        "/tickets/7461",
        headers=staff
    ).json()

    assert [
        message["sender_role"]
        for message in detail["messages"]
    ] == ["staff", "staff"]

    assert detail["messages"][1]["content"] == "Answer two."

    # The single "reply" field still exposes the latest.
    assert detail["reply"]["content"] == "Answer two."


# --------------------------------------------------
# ONLY WHILE THE TICKET IS OPEN
# --------------------------------------------------

def test_resolved_or_closed_ticket_rejects_replies(client):

    staff = auth_headers(client)

    resolved_customer = sign_in_as_customer(client, 8421)

    post_ticket(client, 7421, customer_id=8421)
    set_status(client, 7421, "In Progress", staff)
    assert set_status(
        client, 7421, "Resolved", staff
    ).status_code == 200

    closed_customer = sign_in_as_customer(client, 8431)

    post_ticket(client, 7431, customer_id=8431)
    assert set_status(
        client, 7431, "Closed", staff
    ).status_code == 200

    for ticket_id, headers in (
        (7421, resolved_customer),
        (7431, closed_customer)
    ):
        response = client.post(
            f"/tickets/{ticket_id}/messages",
            json={"content": "One more thing..."},
            headers=headers
        )

        assert response.status_code == 409
        assert "new ticket" in response.json()["detail"].lower()


def test_customer_cannot_reply_to_another_customers_ticket(
    client
):

    other_customer = sign_in_as_customer(client, 791)

    # Ticket 7441 belongs to customer 8441 by default.
    post_ticket(client, 7441)

    response = client.post(
        "/tickets/7441/messages",
        json={"content": "Let me in."},
        headers=other_customer
    )

    assert response.status_code == 404


# --------------------------------------------------
# INBOUND ONLY: STAFF USE /replies, NOT /messages
# --------------------------------------------------

def test_staff_cannot_use_the_customer_message_endpoint(
    client
):

    staff = auth_headers(client)

    post_ticket(client, 7451, headers=staff)

    response = client.post(
        "/tickets/7451/messages",
        json={"content": "Hello from the team."},
        headers=staff
    )

    assert response.status_code == 403
    assert "replies" in response.json()["detail"]


def test_empty_message_is_rejected(client):

    customer = sign_in_as_customer(client, 801)

    post_ticket(client, 7471, customer_id=801)

    response = client.post(
        "/tickets/7471/messages",
        json={"content": "   "},
        headers=customer
    )

    assert response.status_code == 422


# --------------------------------------------------
# MIGRATION: REPLIES WRITTEN BEFORE THE THREAD
# --------------------------------------------------

def test_legacy_replies_are_imported_into_the_thread(
    tmp_path
):

    database = tmp_path / "legacy.db"

    storage = SQLiteStorage(str(database))

    storage.add_customer(
        Customer(
            customer_id=701,
            full_name="Legacy Customer",
            email="legacy@example.com"
        )
    )

    # A reply stored before ticket_messages existed.
    with storage._connect() as connection:
        connection.execute(
            """
            INSERT INTO tickets (
                ticket_id, customer_id, subject,
                description, priority, status,
                reply_content, reply_sent_at, reply_sent_by,
                created_at, updated_at
            )
            VALUES (
                777, 701, 'Old ticket', 'It broke.',
                'Low', 'Open',
                'Old answer', '2026-01-01 10:00:00', 9,
                '2026-01-01 09:00:00', '2026-01-01 09:00:00'
            )
            """
        )

    # Reopening the storage runs the startup backfill.
    reopened = SQLiteStorage(str(database))

    messages = reopened.get_ticket_messages(777)

    assert len(messages) == 1
    assert messages[0]["sender_role"] == "staff"
    assert messages[0]["content"] == "Old answer"
    assert messages[0]["sent_at"] == "2026-01-01 10:00:00"

    # Idempotent: a second startup must not duplicate it.
    SQLiteStorage(str(database))

    assert len(reopened.get_ticket_messages(777)) == 1
