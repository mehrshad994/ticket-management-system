
import pytest

from storage.sqlite_storage import SQLiteStorage

from models.customer import Customer
from models.ticket import Ticket
from models.enums import TicketStatus, TicketPriority


@pytest.fixture
def storage(tmp_path):
    database_path = tmp_path / "test_pagination.db"

    return SQLiteStorage(
        file_path=database_path
    )


def create_ticket(
    ticket_id,
    subject,
    priority=TicketPriority.MEDIUM,
    status=TicketStatus.OPEN
):
    customer = Customer(
        customer_id=ticket_id,
        full_name=f"Customer {ticket_id}",
        email=f"customer{ticket_id}@example.com"
    )

    return Ticket(
        ticket_id=ticket_id,
        customer=customer,
        subject=subject,
        description=f"Description for ticket {ticket_id}",
        priority=priority,
        status=status
    )


def populate_storage(storage):
    tickets = [
        create_ticket(
            1,
            "Payment issue",
            TicketPriority.HIGH,
            TicketStatus.OPEN
        ),
        create_ticket(
            2,
            "Shipping delay",
            TicketPriority.LOW,
            TicketStatus.RESOLVED
        ),
        create_ticket(
            3,
            "Login problem",
            TicketPriority.URGENT,
            TicketStatus.IN_PROGRESS
        ),
        create_ticket(
            4,
            "Refund request",
            TicketPriority.MEDIUM,
            TicketStatus.OPEN
        ),
        create_ticket(
            5,
            "Payment failed",
            TicketPriority.HIGH,
            TicketStatus.CLOSED
        )
    ]

    for ticket in tickets:
        storage.add(ticket)


def test_pagination_returns_correct_page(storage):
    populate_storage(storage)

    result = storage.get_page(
        page=1,
        page_size=2
    )

    assert result["total"] == 5
    assert result["total_pages"] == 3
    assert len(result["items"]) == 2

    assert [
        ticket.ticket_id
        for ticket in result["items"]
    ] == [1, 2]


def test_pagination_returns_second_page(storage):
    populate_storage(storage)

    result = storage.get_page(
        page=2,
        page_size=2
    )

    assert [
        ticket.ticket_id
        for ticket in result["items"]
    ] == [3, 4]


def test_filter_by_status(storage):
    populate_storage(storage)

    result = storage.get_page(
        ticket_status=TicketStatus.OPEN
    )

    assert result["total"] == 2

    assert {
        ticket.ticket_id
        for ticket in result["items"]
    } == {1, 4}


def test_filter_by_priority(storage):
    populate_storage(storage)

    result = storage.get_page(
        priority=TicketPriority.HIGH
    )

    assert result["total"] == 2

    assert {
        ticket.ticket_id
        for ticket in result["items"]
    } == {1, 5}


def test_combined_filters(storage):
    populate_storage(storage)

    result = storage.get_page(
        ticket_status=TicketStatus.OPEN,
        priority=TicketPriority.HIGH
    )

    assert result["total"] == 1
    assert result["items"][0].ticket_id == 1


def test_search_by_subject(storage):
    populate_storage(storage)

    result = storage.get_page(
        keyword="payment"
    )

    assert result["total"] == 2

    assert {
        ticket.ticket_id
        for ticket in result["items"]
    } == {1, 5}


def test_sort_by_priority_ascending(storage):
    populate_storage(storage)

    result = storage.get_page(
        sort_by="priority",
        sort_order="asc"
    )

    priorities = [
        ticket.priority
        for ticket in result["items"]
    ]

    assert priorities == [
        TicketPriority.LOW,
        TicketPriority.MEDIUM,
        TicketPriority.HIGH,
        TicketPriority.HIGH,
        TicketPriority.URGENT
    ]


def test_sort_by_ticket_id_descending(storage):
    populate_storage(storage)

    result = storage.get_page(
        sort_by="ticket_id",
        sort_order="desc"
    )

    assert [
        ticket.ticket_id
        for ticket in result["items"]
    ] == [5, 4, 3, 2, 1]


def test_empty_result(storage):
    populate_storage(storage)

    result = storage.get_page(
        ticket_status=TicketStatus.CLOSED,
        priority=TicketPriority.LOW
    )

    assert result["total"] == 0
    assert result["total_pages"] == 0
    assert result["items"] == []


def test_page_beyond_available_results(storage):
    populate_storage(storage)

    result = storage.get_page(
        page=10,
        page_size=2
    )

    assert result["total"] == 5
    assert result["items"] == []
