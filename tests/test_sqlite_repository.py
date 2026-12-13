
import pytest

from storage.sqlite_storage import SQLiteStorage

from models.customer import Customer
from models.ticket import Ticket
from models.enums import TicketPriority

from utils.exceptions import (
    DuplicateTicketError,
    TicketNotFoundError
)


@pytest.fixture
def storage(tmp_path):

    return SQLiteStorage(
        file_path=tmp_path / "repository_test.db"
    )


@pytest.fixture
def sample_ticket():

    customer = Customer(
        customer_id=1,
        full_name="Ali Ahmadi",
        email="ali@example.com"
    )

    return Ticket(
        ticket_id=100,
        customer=customer,
        subject="Payment problem",
        description="Payment was completed but order was not registered.",
        priority=TicketPriority.HIGH
    )


def test_add_and_get_ticket(storage, sample_ticket):

    storage.add(sample_ticket)

    loaded_ticket = storage.get_by_id(100)

    assert loaded_ticket is not None
    assert loaded_ticket.ticket_id == 100
    assert loaded_ticket.subject == "Payment problem"
    assert loaded_ticket.customer.full_name == "Ali Ahmadi"


def test_get_all_tickets(storage, sample_ticket):

    storage.add(sample_ticket)

    tickets = storage.get_all()

    assert len(tickets) == 1
    assert tickets[0].ticket_id == 100


def test_update_ticket(storage, sample_ticket):

    storage.add(sample_ticket)

    sample_ticket.change_priority(
        TicketPriority.URGENT
    )

    sample_ticket.subject = "Updated payment problem"

    storage.update(sample_ticket)

    loaded_ticket = storage.get_by_id(100)

    assert loaded_ticket.priority == TicketPriority.URGENT
    assert loaded_ticket.subject == "Updated payment problem"


def test_delete_ticket(storage, sample_ticket):

    storage.add(sample_ticket)

    storage.delete(100)

    assert storage.get_by_id(100) is None


def test_add_duplicate_ticket(storage, sample_ticket):

    storage.add(sample_ticket)

    with pytest.raises(DuplicateTicketError):
        storage.add(sample_ticket)


def test_update_nonexistent_ticket(storage, sample_ticket):

    with pytest.raises(TicketNotFoundError):
        storage.update(sample_ticket)


def test_delete_nonexistent_ticket(storage):

    with pytest.raises(TicketNotFoundError):
        storage.delete(999)
