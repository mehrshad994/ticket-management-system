
import pytest

from storage.sqlite_storage import SQLiteStorage
from services.ticket_manager import TicketManager

from models.customer import Customer
from models.support_agent import SupportAgent
from models.enums import TicketPriority, TicketStatus

from utils.exceptions import TicketNotFoundError


@pytest.fixture
def manager(tmp_path):

    storage = SQLiteStorage(
        file_path=tmp_path / "manager_test.db"
    )

    return TicketManager(
        repository=storage
    )


@pytest.fixture
def customer():

    return Customer(
        customer_id=1,
        full_name="Ali Ahmadi",
        email="ali@example.com"
    )


@pytest.fixture
def agent():

    return SupportAgent(
        agent_id=10,
        full_name="Sara Mohammadi",
        email="sara@example.com",
        department="Technical Support"
    )


@pytest.fixture
def sample_ticket(manager, customer):

    return manager.create_ticket(
        ticket_id=100,
        customer=customer,
        subject="Login problem",
        description="Cannot log in to my account.",
        priority=TicketPriority.MEDIUM
    )


def test_manager_creates_ticket_in_repository(
    manager,
    customer
):

    ticket = manager.create_ticket(
        ticket_id=101,
        customer=customer,
        subject="Order problem",
        description="Order status is not updated."
    )

    loaded_ticket = manager.get_ticket(101)

    assert loaded_ticket is not None
    assert loaded_ticket.subject == ticket.subject


def test_manager_updates_ticket_status(
    manager,
    sample_ticket
):

    manager.update_ticket_status(
        100,
        TicketStatus.IN_PROGRESS
    )

    loaded_ticket = manager.get_ticket(100)

    assert loaded_ticket.status == TicketStatus.IN_PROGRESS


def test_manager_updates_ticket_priority(
    manager,
    sample_ticket
):

    manager.change_ticket_priority(
        100,
        TicketPriority.URGENT
    )

    loaded_ticket = manager.get_ticket(100)

    assert loaded_ticket.priority == TicketPriority.URGENT


def test_manager_assigns_agent(
    manager,
    sample_ticket,
    agent
):

    manager.assign_agent(
        100,
        agent
    )

    loaded_ticket = manager.get_ticket(100)

    assert loaded_ticket.assigned_agent is not None
    assert loaded_ticket.assigned_agent.agent_id == 10


def test_manager_deletes_ticket(
    manager,
    sample_ticket
):

    manager.delete_ticket(100)

    assert manager.get_ticket(100) is None


def test_manager_counts_repository_tickets(
    manager,
    customer
):

    manager.create_ticket(
        ticket_id=101,
        customer=customer,
        subject="First ticket",
        description="First description"
    )

    manager.create_ticket(
        ticket_id=102,
        customer=customer,
        subject="Second ticket",
        description="Second description"
    )

    assert manager.get_ticket_count() == 2


def test_manager_raises_for_missing_ticket(manager):

    with pytest.raises(TicketNotFoundError):
        manager.update_ticket_status(
            999,
            TicketStatus.IN_PROGRESS
        )


def test_repository_data_survives_manager_recreation(
    tmp_path,
    customer
):

    storage = SQLiteStorage(
        file_path=tmp_path / "persistent_test.db"
    )

    first_manager = TicketManager(
        repository=storage
    )

    first_manager.create_ticket(
        ticket_id=200,
        customer=customer,
        subject="Persistent ticket",
        description="This ticket must survive."
    )

    second_manager = TicketManager(
        repository=storage
    )

    loaded_ticket = second_manager.get_ticket(200)

    assert loaded_ticket is not None
    assert loaded_ticket.subject == "Persistent ticket"
