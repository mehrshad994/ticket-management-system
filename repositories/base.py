
from abc import ABC, abstractmethod

from utils.exceptions import (
    TicketNotFoundError,
    DuplicateTicketError
)


class TicketRepository(ABC):

    @abstractmethod
    def save(self, tickets):
        pass

    @abstractmethod
    def load(self):
        pass

    def add(self, ticket):
        tickets = self.load()

        if any(
            existing.ticket_id == ticket.ticket_id
            for existing in tickets
        ):
            raise DuplicateTicketError(
                f"Ticket with ID {ticket.ticket_id} already exists."
            )

        tickets.append(ticket)
        self.save(tickets)

    def get_by_id(self, ticket_id):
        for ticket in self.load():
            if ticket.ticket_id == ticket_id:
                return ticket

        return None

    def get_all(self):
        return self.load()

    def update(self, ticket):
        tickets = self.load()

        for index, existing in enumerate(tickets):
            if existing.ticket_id == ticket.ticket_id:
                tickets[index] = ticket
                self.save(tickets)
                return ticket

        raise TicketNotFoundError(
            f"Ticket with ID {ticket.ticket_id} was not found."
        )

    def delete(self, ticket_id):
        tickets = self.load()

        for index, ticket in enumerate(tickets):
            if ticket.ticket_id == ticket_id:
                deleted_ticket = tickets.pop(index)
                self.save(tickets)
                return deleted_ticket

        raise TicketNotFoundError(
            f"Ticket with ID {ticket_id} was not found."
        )
