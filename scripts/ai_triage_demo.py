
import json
import sys

from config.settings import load_settings

from models.customer import Customer
from models.enums import TicketPriority

from services.ticket_manager import TicketManager

from storage.sqlite_storage import SQLiteStorage

from ai.client import LLMClient
from ai.triage import triage_ticket

from utils.exceptions import LLMError


DEMO_TICKET_ID = 999001


def ensure_demo_ticket(manager):

    ticket = manager.get_ticket(DEMO_TICKET_ID)

    if ticket is not None:
        return ticket

    customer = Customer(
        customer_id=999001,
        full_name="Demo Customer",
        email="demo@example.com"
    )

    return manager.create_ticket(
        ticket_id=DEMO_TICKET_ID,
        customer=customer,
        subject="Card charged but subscription not activated",
        description=(
            "I paid for the annual plan three days ago. "
            "My bank shows the money left my account, but "
            "my account still shows the free plan and I "
            "cannot export my reports. This is blocking "
            "our monthly closing."
        ),
        priority=TicketPriority.MEDIUM
    )


def main():

    try:
        settings = load_settings()

        storage = SQLiteStorage(
            file_path=settings["storage"]["file_path"]
        )

        manager = TicketManager(repository=storage)

        ticket = ensure_demo_ticket(manager)

        client = LLMClient.from_environment()

    except (LLMError, OSError, ValueError) as error:
        print(f"Setup failed: {error}")
        return 1

    try:
        print(f"Ticket #{ticket.ticket_id}: {ticket.subject}")
        print(f"Current priority: {ticket.priority.value}")
        print("")

        result = triage_ticket(
            client,
            ticket
        )

        print(json.dumps(
            result.as_dict(),
            indent=2,
            ensure_ascii=False
        ))

        print("")
        print(f"Model used: {client.model}")

    except LLMError as error:
        print(f"Triage failed: {error}")
        return 1

    finally:
        client.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
