from enum import Enum


class TicketStatus(Enum):
    OPEN = "Open"
    IN_PROGRESS = "In Progress"
    RESOLVED = "Resolved"
    CLOSED = "Closed"


class TicketPriority(Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    URGENT = "Urgent"


class UserRole(Enum):

    ADMIN = "Admin"
    AGENT = "Agent"
    CUSTOMER = "Customer"
