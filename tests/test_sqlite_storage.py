
from storage.sqlite_storage import SQLiteStorage

from models.customer import Customer
from models.support_agent import SupportAgent
from models.ticket import Ticket

from models.enums import TicketPriority, TicketStatus


def test_sqlite_save_and_load(tmp_path):

    database_path = tmp_path / "test.db"

    storage = SQLiteStorage(
        file_path=database_path
    )

    customer = Customer(
        customer_id=501,
        full_name="Test Customer",
        email="test@example.com"
    )

    ticket = Ticket(
        ticket_id=1501,
        customer=customer,
        subject="Database Test",
        description="Testing SQLite storage.",
        priority=TicketPriority.HIGH
    )

    storage.save([ticket])

    loaded_tickets = storage.load()

    assert len(loaded_tickets) == 1

    loaded_ticket = loaded_tickets[0]

    assert loaded_ticket.ticket_id == 1501
    assert loaded_ticket.subject == "Database Test"
    assert loaded_ticket.priority == TicketPriority.HIGH
    assert loaded_ticket.status == TicketStatus.OPEN

    assert loaded_ticket.customer.customer_id == 501


def test_sqlite_relationships(tmp_path):

    database_path = tmp_path / "relationships.db"

    storage = SQLiteStorage(
        file_path=database_path
    )

    customer = Customer(
        customer_id=502,
        full_name="Relationship Customer",
        email="relationship@example.com"
    )

    agent = SupportAgent(
        agent_id=601,
        full_name="Support Agent",
        email="agent@example.com",
        department="Technical Support"
    )

    ticket = Ticket(
        ticket_id=1502,
        customer=customer,
        subject="Relationship Test",
        description="Testing database relationships.",
        priority=TicketPriority.URGENT
    )

    ticket.assign_agent(agent)

    storage.save([ticket])

    loaded_tickets = storage.load()

    loaded_ticket = loaded_tickets[0]

    assert loaded_ticket.customer.customer_id == 502

    assert loaded_ticket.assigned_agent is not None

    assert loaded_ticket.assigned_agent.agent_id == 601

    assert (
        loaded_ticket.assigned_agent.department
        == "Technical Support"
    )


def test_sqlite_empty_database(tmp_path):

    database_path = tmp_path / "empty.db"

    storage = SQLiteStorage(
        file_path=database_path
    )

    loaded_tickets = storage.load()

    assert loaded_tickets == []
