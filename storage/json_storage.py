
import json
from pathlib import Path
from repositories.base import TicketRepository
from models.ticket import Ticket
from models.customer import Customer
from models.support_agent import SupportAgent
from models.enums import TicketStatus, TicketPriority

from utils.exceptions import InvalidObjectTypeError


class JSONStorage(TicketRepository):

    def __init__(self, file_path="data/tickets.json"):
        self.file_path = Path(file_path)

    def _ticket_to_dict(self, ticket: Ticket):

        if not isinstance(ticket, Ticket):
            raise InvalidObjectTypeError(
                "Only Ticket objects can be serialized."
            )

        return ticket.get_details()

    def _dict_to_ticket(self, data: dict):

        customer_data = data["customer"]

        customer = Customer(
            customer_id=customer_data["customer_id"],
            full_name=customer_data["full_name"],
            email=customer_data["email"]
        )

        agent_data = data.get("assigned_agent")

        agent = None

        if agent_data is not None:
            agent = SupportAgent(
                agent_id=agent_data["agent_id"],
                full_name=agent_data["full_name"],
                email=agent_data["email"],
                department=agent_data["department"]
            )

        ticket = Ticket(
            ticket_id=data["ticket_id"],
            customer=customer,
            subject=data["subject"],
            description=data["description"],
            priority=TicketPriority(data["priority"]),
            status=TicketStatus(data["status"])
        )

        if agent is not None:
            ticket._assigned_agent = agent

        return ticket

    def save(self, tickets):

        if not isinstance(tickets, list):
            raise InvalidObjectTypeError(
                "Tickets must be provided as a list."
            )

        data = [
            self._ticket_to_dict(ticket)
            for ticket in tickets
        ]

        self.file_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        with self.file_path.open("w", encoding="utf-8") as file:
            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=4
            )

    def load(self):

        if not self.file_path.exists():
            return []

        with self.file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, list):
            raise ValueError(
                "JSON storage must contain a list of tickets."
            )

        return [
            self._dict_to_ticket(ticket_data)
            for ticket_data in data
        ]
