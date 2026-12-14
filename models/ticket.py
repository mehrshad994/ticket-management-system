
from models.enums import TicketStatus, TicketPriority
from models.customer import Customer
from models.support_agent import SupportAgent

from utils.validators import (
    validate_positive_integer,
    validate_non_empty_string
)

from utils.exceptions import (
    InvalidObjectTypeError,
    InvalidTicketOperationError
)


class Ticket:

    ALLOWED_TRANSITIONS = {
        TicketStatus.OPEN: {
            TicketStatus.IN_PROGRESS,
            TicketStatus.CLOSED
        },
        TicketStatus.IN_PROGRESS: {
            TicketStatus.RESOLVED,
            TicketStatus.OPEN
        },
        TicketStatus.RESOLVED: {
            TicketStatus.CLOSED,
            TicketStatus.IN_PROGRESS
        },
        TicketStatus.CLOSED: set()
    }

    def __init__(
        self,
        ticket_id: int,
        customer: Customer,
        subject: str,
        description: str,
        priority: TicketPriority = TicketPriority.MEDIUM,
        status: TicketStatus = TicketStatus.OPEN
    ):

        self.ticket_id = validate_positive_integer(
            ticket_id,
            "Ticket ID"
        )

        if not isinstance(customer, Customer):
            raise InvalidObjectTypeError(
                "Customer must be a Customer object."
            )

        if not isinstance(priority, TicketPriority):
            raise InvalidObjectTypeError(
                "Priority must be a TicketPriority value."
            )

        if not isinstance(status, TicketStatus):
            raise InvalidObjectTypeError(
                "Status must be a TicketStatus value."
            )

        self.customer = customer

        self.subject = validate_non_empty_string(
            subject,
            "Subject"
        )

        self.description = validate_non_empty_string(
            description,
            "Description"
        )

        self._priority = priority
        self._status = status
        self._assigned_agent = None

        # Set by storage when a background AI triage
        # suggestion exists for this ticket (None otherwise).
        self.ai_suggestion = None

        # Set by storage when a background RAG reply draft
        # exists for this ticket (None otherwise).
        self.ai_reply = None

        # Set by storage when a human has actually sent a
        # reply to the customer ({content, sent_at, sent_by}).
        self.reply = None

        # Conversation thread ({message_id, sender_role,
        # content, sent_at}), oldest first. Loaded from the
        # database when the ticket detail is fetched; the
        # original request (description) is always its
        # first message even though it is not a row here.
        self.messages = []

        # Creation timestamp as stored by the database
        # (None when unknown), used to list newest first.
        self.created_at = None

    @property
    def status(self):
        return self._status

    @property
    def priority(self):
        return self._priority

    @property
    def assigned_agent(self):
        return self._assigned_agent

    def update_status(self, new_status: TicketStatus):

        if not isinstance(new_status, TicketStatus):
            raise InvalidObjectTypeError(
                "Status must be a TicketStatus value."
            )

        if new_status == self._status:
            return

        if self._status == TicketStatus.CLOSED:
            raise InvalidTicketOperationError(
                "A closed ticket cannot be reopened."
            )

        allowed_statuses = self.ALLOWED_TRANSITIONS[self._status]

        if new_status not in allowed_statuses:
            raise InvalidTicketOperationError(
                f"Cannot change status from {self._status.value} "
                f"to {new_status.value}."
            )

        self._status = new_status

    def change_priority(self, new_priority: TicketPriority):

        if not isinstance(new_priority, TicketPriority):
            raise InvalidObjectTypeError(
                "Priority must be a TicketPriority value."
            )

        if self._status == TicketStatus.CLOSED:
            raise InvalidTicketOperationError(
                "Priority of a closed ticket cannot be changed."
            )

        self._priority = new_priority

    def assign_agent(self, agent: SupportAgent):

        if not isinstance(agent, SupportAgent):
            raise InvalidObjectTypeError(
                "Agent must be a SupportAgent object."
            )

        if self._status == TicketStatus.CLOSED:
            raise InvalidTicketOperationError(
                "A closed ticket cannot be assigned."
            )

        self._assigned_agent = agent

    def unassign_agent(self):

        if self._status == TicketStatus.CLOSED:
            raise InvalidTicketOperationError(
                "A closed ticket cannot be unassigned."
            )

        self._assigned_agent = None

    def get_details(self):

        return {
            "ticket_id": self.ticket_id,
            "customer": self.customer.get_details(),
            "subject": self.subject,
            "description": self.description,
            "priority": self._priority.value,
            "status": self._status.value,
            "assigned_agent": (
                self._assigned_agent.get_details()
                if self._assigned_agent is not None
                else None
            )
        }
