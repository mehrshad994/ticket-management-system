
from models.ticket import Ticket
from models.customer import Customer
from models.support_agent import SupportAgent
from models.enums import TicketStatus, TicketPriority

from repositories.base import TicketRepository

from utils.exceptions import (
    InvalidObjectTypeError,
    TicketNotFoundError,
    InvalidInputError,
    DuplicateTicketError
)

from utils.validators import validate_positive_integer


# Answer-state buckets behind the ticket list tabs. The SQL
# twin lives in storage.sqlite_storage.TICKET_BUCKETS; these
# names are the shared contract between the API, the
# repository and the in-memory fallback.
TICKET_BUCKETS = ("new", "working", "replied", "closed")


def bucket_matches(bucket, ticket):
    """Python twin of the storage bucket conditions."""

    messages = getattr(ticket, "messages", None) or []

    if messages:
        last_role = messages[-1].get("sender_role")

    elif getattr(ticket, "reply", None) is not None:
        # Legacy ticket: a reply exists but no thread rows
        # were written for it.
        last_role = "staff"

    else:
        # Only the original request exists so far.
        last_role = "customer"

    if bucket == "new":
        return (
            ticket.status == TicketStatus.OPEN
            and last_role == "customer"
        )

    if bucket == "working":
        return ticket.status == TicketStatus.IN_PROGRESS

    if bucket == "replied":
        return (
            ticket.status == TicketStatus.OPEN
            and last_role == "staff"
        )

    return ticket.status in (
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED
    )


class TicketManager:

    def __init__(
        self,
        repository: TicketRepository = None
    ):

        if (
            repository is not None
            and not isinstance(repository, TicketRepository)
        ):
            raise InvalidObjectTypeError(
                "Repository must implement TicketRepository."
            )

        self._repository = repository
        self._tickets = []

    def add_ticket(self, ticket: Ticket):

        if not isinstance(ticket, Ticket):
            raise InvalidObjectTypeError(
                "Only Ticket objects can be added."
            )

        existing_ticket = self.get_ticket(
            ticket.ticket_id
        )

        if existing_ticket is not None:
            raise DuplicateTicketError(
                f"Ticket with ID {ticket.ticket_id} already exists."
            )

        if self._repository is not None:
            self._repository.add(ticket)
        else:
            self._tickets.append(ticket)

    def create_ticket(
        self,
        ticket_id: int,
        customer: Customer,
        subject: str,
        description: str,
        priority: TicketPriority = TicketPriority.MEDIUM
    ):

        ticket = Ticket(
            ticket_id=ticket_id,
            customer=customer,
            subject=subject,
            description=description,
            priority=priority
        )

        self.add_ticket(ticket)

        return ticket

    def get_ticket(self, ticket_id: int):

        validate_positive_integer(
            ticket_id,
            "Ticket ID"
        )

        if self._repository is not None:
            return self._repository.get_by_id(ticket_id)

        for ticket in self._tickets:
            if ticket.ticket_id == ticket_id:
                return ticket

        return None

    def get_customer(self, customer_id):

        customer_id = validate_positive_integer(
            customer_id,
            "Customer ID"
        )

        repository_method = getattr(
            self._repository,
            "get_customer_by_id",
            None
        )

        if not callable(repository_method):
            raise InvalidInputError(
                "Repository does not support customer lookup."
            )

        return repository_method(customer_id)

    def add_customer(self, customer):

        if not isinstance(customer, Customer):
            raise InvalidObjectTypeError(
                "Only Customer objects can be added."
            )

        repository_method = getattr(
            self._repository,
            "add_customer",
            None
        )

        if not callable(repository_method):
            raise InvalidInputError(
                "Repository does not support customer creation."
            )

        return repository_method(customer)

    def get_support_agent(self, agent_id):

        agent_id = validate_positive_integer(
            agent_id,
            "Agent ID"
        )

        repository_method = getattr(
            self._repository,
            "get_support_agent_by_id",
            None
        )

        if not callable(repository_method):
            raise InvalidInputError(
                "Repository does not support support agent lookup."
            )

        return repository_method(agent_id)

    def get_all_tickets(self):

        if self._repository is not None:
            return self._repository.get_all()

        return self._tickets.copy()

    def delete_ticket(self, ticket_id: int):

        ticket = self.get_ticket(ticket_id)

        if ticket is None:
            raise TicketNotFoundError(
                f"Ticket with ID {ticket_id} was not found."
            )

        if self._repository is not None:
            self._repository.delete(ticket_id)
        else:
            self._tickets.remove(ticket)

        return ticket

    def filter_by_status(self, status: TicketStatus):

        if not isinstance(status, TicketStatus):
            raise InvalidObjectTypeError(
                "Status must be a TicketStatus value."
            )

        return [
            ticket for ticket in self.get_all_tickets()
            if ticket.status == status
        ]

    def filter_by_priority(self, priority: TicketPriority):

        if not isinstance(priority, TicketPriority):
            raise InvalidObjectTypeError(
                "Priority must be a TicketPriority value."
            )

        return [
            ticket for ticket in self.get_all_tickets()
            if ticket.priority == priority
        ]

    def search_tickets(self, keyword: str):

        if not isinstance(keyword, str):
            raise InvalidObjectTypeError(
                "Search keyword must be a string."
            )

        keyword = keyword.strip().lower()

        if not keyword:
            raise InvalidInputError(
                "Search keyword cannot be empty."
            )

        results = []

        for ticket in self.get_all_tickets():

            searchable_text = (
                f"{ticket.subject} "
                f"{ticket.description} "
                f"{ticket.customer.full_name}"
            ).lower()

            if keyword in searchable_text:
                results.append(ticket)

        return results

    def get_ticket_page(
        self,
        ticket_status=None,
        priority=None,
        keyword=None,
        page=1,
        page_size=10,
        sort_by="ticket_id",
        sort_order="asc",
        customer_id=None,
        assigned_agent_id=None,
        bucket=None
    ):

        validate_positive_integer(page, "Page")
        validate_positive_integer(page_size, "Page size")

        if page_size > 100:
            raise InvalidInputError(
                "Page size cannot exceed 100."
            )

        if customer_id is not None:
            validate_positive_integer(customer_id, "Customer ID")

        if assigned_agent_id is not None:
            validate_positive_integer(
                assigned_agent_id,
                "Assigned Agent ID"
            )

        if (
            ticket_status is not None
            and not isinstance(ticket_status, TicketStatus)
        ):
            raise InvalidObjectTypeError(
                "Status must be a TicketStatus value."
            )

        if (
            priority is not None
            and not isinstance(priority, TicketPriority)
        ):
            raise InvalidObjectTypeError(
                "Priority must be a TicketPriority value."
            )

        if keyword is not None:

            if not isinstance(keyword, str):
                raise InvalidObjectTypeError(
                    "Search keyword must be a string."
                )

            keyword = keyword.strip().lower()

            if not keyword:
                raise InvalidInputError(
                    "Search keyword cannot be empty."
                )

        allowed_sort_fields = [
            "ticket_id",
            "created_at",
            "priority",
            "status"
        ]

        if sort_by not in allowed_sort_fields:
            raise InvalidInputError(
                "Invalid sorting field."
            )

        if sort_order not in ["asc", "desc"]:
            raise InvalidInputError(
                "Invalid sorting order."
            )

        if bucket is not None and bucket not in TICKET_BUCKETS:
            raise InvalidInputError(
                "Invalid ticket bucket."
            )

        if self._repository is not None:
            return self._repository.get_page(
                ticket_status=ticket_status,
                priority=priority,
                keyword=keyword,
                page=page,
                page_size=page_size,
                sort_by=sort_by,
                sort_order=sort_order,
                customer_id=customer_id,
                assigned_agent_id=assigned_agent_id,
                bucket=bucket
            )

        tickets = self.get_all_tickets()

        if customer_id is not None:
            tickets = [
                ticket for ticket in tickets
                if ticket.customer.customer_id == customer_id
            ]

        if assigned_agent_id is not None:
            tickets = [
                ticket for ticket in tickets
                if (
                    ticket.assigned_agent is not None
                    and ticket.assigned_agent.agent_id == assigned_agent_id
                )
            ]

        if ticket_status is not None:
            tickets = [
                ticket for ticket in tickets
                if ticket.status == ticket_status
            ]

        if priority is not None:
            tickets = [
                ticket for ticket in tickets
                if ticket.priority == priority
            ]

        if keyword is not None:
            tickets = [
                ticket for ticket in tickets
                if keyword in (
                    f"{ticket.subject} "
                    f"{ticket.description} "
                    f"{ticket.customer.full_name}"
                ).lower()
            ]

        if bucket is not None:
            tickets = [
                ticket for ticket in tickets
                if bucket_matches(bucket, ticket)
            ]

        priority_order = {
            TicketPriority.LOW: 1,
            TicketPriority.MEDIUM: 2,
            TicketPriority.HIGH: 3,
            TicketPriority.URGENT: 4
        }

        status_order = {
            TicketStatus.OPEN: 1,
            TicketStatus.IN_PROGRESS: 2,
            TicketStatus.RESOLVED: 3,
            TicketStatus.CLOSED: 4
        }

        if sort_by == "ticket_id":
            def sort_key(ticket):
                return ticket.ticket_id

        elif sort_by == "created_at":
            # Newest first when asked; tickets without a
            # recorded timestamp sort after dated ones.
            def sort_key(ticket):
                return getattr(ticket, "created_at", None) or ""

        elif sort_by == "priority":
            def sort_key(ticket):
                return priority_order[ticket.priority]

        else:
            def sort_key(ticket):
                return status_order[ticket.status]

        tickets.sort(
            key=lambda ticket: (
                sort_key(ticket),
                ticket.ticket_id
            ),
            reverse=(sort_order == "desc")
        )

        total = len(tickets)

        total_pages = (
            (total + page_size - 1) // page_size
        )

        start_index = (page - 1) * page_size

        paginated_tickets = tickets[
            start_index:start_index + page_size
        ]

        return {
            "items": paginated_tickets,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages
        }

    def count_buckets(
        self,
        priority=None,
        keyword=None,
        customer_id=None,
        assigned_agent_id=None
    ):
        """Counts for every answer-state bucket.

        Applies the same scope / priority / search filters
        as the list so each tab always shows the size it
        would actually have, but ignores status and bucket
        so all four counts come back at once.
        """

        if keyword is not None:
            keyword = keyword.strip().lower()

            if not keyword:
                raise InvalidInputError(
                    "Search keyword cannot be empty."
                )

        if self._repository is not None:
            return self._repository.count_buckets(
                customer_id=customer_id,
                assigned_agent_id=assigned_agent_id,
                priority=priority,
                keyword=keyword
            )

        # In-memory path: derive each count from the very
        # same paginated filter the list uses.
        return {
            bucket: self.get_ticket_page(
                bucket=bucket,
                priority=priority,
                keyword=keyword,
                page=1,
                page_size=1,
                customer_id=customer_id,
                assigned_agent_id=assigned_agent_id
            )["total"]
            for bucket in TICKET_BUCKETS
        }

    def update_ticket_status(
        self,
        ticket_id: int,
        new_status: TicketStatus
    ):

        ticket = self.get_ticket(ticket_id)

        if ticket is None:
            raise TicketNotFoundError(
                f"Ticket with ID {ticket_id} was not found."
            )

        ticket.update_status(new_status)

        self._persist_ticket_update(ticket)

        return ticket

    def change_ticket_priority(
        self,
        ticket_id: int,
        new_priority: TicketPriority
    ):

        ticket = self.get_ticket(ticket_id)

        if ticket is None:
            raise TicketNotFoundError(
                f"Ticket with ID {ticket_id} was not found."
            )

        ticket.change_priority(new_priority)

        self._persist_ticket_update(ticket)

        return ticket

    def assign_agent(
        self,
        ticket_id: int,
        agent: SupportAgent
    ):

        ticket = self.get_ticket(ticket_id)

        if ticket is None:
            raise TicketNotFoundError(
                f"Ticket with ID {ticket_id} was not found."
            )

        ticket.assign_agent(agent)

        self._persist_ticket_update(ticket)

        return ticket

    def unassign_agent(self, ticket_id: int):

        ticket = self.get_ticket(ticket_id)

        if ticket is None:
            raise TicketNotFoundError(
                f"Ticket with ID {ticket_id} was not found."
            )

        ticket.unassign_agent()

        self._persist_ticket_update(ticket)

        return ticket

    def _persist_ticket_update(self, ticket):

        if self._repository is not None:
            self._repository.update(ticket)

    def get_ticket_count(self):

        return len(self.get_all_tickets())

    def save_to_storage(
        self,
        storage: TicketRepository
    ):

        storage.save(
            self.get_all_tickets()
        )

    def load_from_storage(
        self,
        storage: TicketRepository
    ):

        loaded_tickets = storage.load()

        loaded_ids = set()

        for ticket in loaded_tickets:

            if not isinstance(ticket, Ticket):
                raise InvalidObjectTypeError(
                    "Storage returned an invalid object."
                )

            if ticket.ticket_id in loaded_ids:
                raise DuplicateTicketError(
                    f"Duplicate ticket ID found: {ticket.ticket_id}."
                )

            loaded_ids.add(ticket.ticket_id)

        self._tickets = loaded_tickets
        self._repository = storage
