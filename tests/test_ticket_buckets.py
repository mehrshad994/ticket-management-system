
"""Tests for the ticket list answer-state buckets.

The list tabs (All / New / In progress / Answered / Closed)
are backed by one partition of every ticket plus per-bucket
counts that share the list's scope, search and priority
filters. The suite stays hermetic: no network, no API key.
"""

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


def buckets_of(response):

    return response.json()["buckets"]


# --------------------------------------------------
# PARTITION AND COUNTS
# --------------------------------------------------

def test_buckets_partition_every_ticket(client):

    headers = auth_headers(client)

    # new: Open, never answered
    post_ticket(client, 7001, headers=headers)

    # replied: Open, answered once
    post_ticket(client, 7002, headers=headers)
    assert send_reply(
        client, 7002, "First answer.", headers
    ).status_code == 201

    # working: In Progress
    post_ticket(client, 7003, headers=headers)
    assert set_status(
        client, 7003, "In Progress", headers
    ).status_code == 200

    # closed: Resolved and Closed both count
    post_ticket(client, 7004, headers=headers)
    set_status(client, 7004, "In Progress", headers)
    assert set_status(
        client, 7004, "Resolved", headers
    ).status_code == 200

    post_ticket(client, 7005, headers=headers)
    assert set_status(
        client, 7005, "Closed", headers
    ).status_code == 200

    response = client.get("/tickets/", headers=headers)

    assert response.status_code == 200

    buckets = buckets_of(response)

    assert buckets == {
        "new": 1,
        "working": 1,
        "replied": 1,
        "closed": 2
    }

    # The four buckets are exhaustive: they add up to the
    # unfiltered total instead of leaking tickets.
    data = response.json()
    assert sum(buckets.values()) == data["total"]
    assert data["total"] == 5


def test_bucket_filter_returns_only_matching_tickets(client):

    headers = auth_headers(client)

    post_ticket(client, 7101, headers=headers)
    post_ticket(client, 7102, headers=headers)
    send_reply(client, 7102, "Answered already.", headers)

    post_ticket(client, 7103, headers=headers)
    set_status(client, 7103, "In Progress", headers)

    post_ticket(client, 7104, headers=headers)
    set_status(client, 7104, "Closed", headers)

    def ids_for(bucket):
        response = client.get(
            f"/tickets/?bucket={bucket}",
            headers=headers
        )
        assert response.status_code == 200
        return [
            item["ticket_id"]
            for item in response.json()["items"]
        ]

    assert ids_for("new") == [7101]
    assert ids_for("replied") == [7102]
    assert ids_for("working") == [7103]
    assert ids_for("closed") == [7104]


def test_every_bucket_count_matches_its_filter(client):

    headers = auth_headers(client)

    post_ticket(client, 7151, headers=headers)
    post_ticket(client, 7152, headers=headers)
    send_reply(client, 7152, "Answer.", headers)
    post_ticket(client, 7153, headers=headers)
    set_status(client, 7153, "In Progress", headers)
    post_ticket(client, 7154, headers=headers)
    set_status(client, 7154, "Closed", headers)

    counts = buckets_of(
        client.get("/tickets/", headers=headers)
    )

    for bucket, expected in counts.items():
        filtered = client.get(
            f"/tickets/?bucket={bucket}&page_size=100",
            headers=headers
        ).json()

        assert filtered["total"] == expected
        assert len(filtered["items"]) == expected


# --------------------------------------------------
# VALIDATION
# --------------------------------------------------

def test_invalid_bucket_is_rejected(client):

    response = client.get(
        "/tickets/?bucket=bogus",
        headers=auth_headers(client)
    )

    assert response.status_code == 422


# --------------------------------------------------
# SCOPING AND FILTERS
# --------------------------------------------------

def test_bucket_counts_are_scoped_to_the_customer(client):

    create_customer_account(
        client, customer_id=731, user_id=731
    )
    create_customer_account(
        client, customer_id=732, user_id=732
    )

    post_ticket(client, 7201, customer_id=731)
    post_ticket(client, 7202, customer_id=732)

    # The other customer's ticket gets an answer; customer
    # 731 must not see any of it in their counts.
    send_reply(
        client,
        7202,
        "Answer for the other customer.",
        auth_headers(client)
    )

    headers = auth_headers_as(
        client,
        "customer731@example.com",
        "CustomerPassword123!"
    )

    data = client.get("/tickets/", headers=headers).json()

    assert data["total"] == 1
    assert data["buckets"] == {
        "new": 1,
        "working": 0,
        "replied": 0,
        "closed": 0
    }


def test_bucket_counts_respect_priority_filter(client):

    headers = auth_headers(client)

    post_ticket(client, 7301, priority="Urgent", headers=headers)
    post_ticket(client, 7302, priority="Low", headers=headers)

    response = client.get(
        "/tickets/",
        params={"priority": "Urgent"},
        headers=headers
    )

    buckets = buckets_of(response)

    assert buckets["new"] == 1
    assert response.json()["total"] == 1
