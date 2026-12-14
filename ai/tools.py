
import json

from dataclasses import dataclass
from typing import Callable

from models.enums import (
    UserRole,
    TicketStatus,
    TicketPriority
)


# --------------------------------------------------
# TOOL REGISTRY
# --------------------------------------------------

@dataclass
class ToolDefinition:

    name: str
    description: str
    parameters: dict
    handler: Callable


class ToolRegistry:
    """Registers tools and converts them to provider specs."""

    def __init__(self):

        self._tools: dict[str, ToolDefinition] = {}

    def register(
        self,
        name: str,
        description: str,
        parameters: dict,
        handler: Callable
    ):

        if name in self._tools:
            raise ValueError(
                f"Tool already registered: {name}"
            )

        self._tools[name] = ToolDefinition(
            name=name,
            description=description,
            parameters=parameters,
            handler=handler
        )

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list:
        return list(self._tools)

    def specs(self) -> list:
        """Tools in the OpenAI-compatible function format."""

        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters
                }
            }
            for tool in self._tools.values()
        ]

    def dispatch(self, name: str, arguments: dict) -> str:
        """Run a tool and always return JSON for the model."""

        tool = self._tools.get(name)

        if tool is None:
            return json.dumps({
                "error": f"Unknown tool: {name}"
            })

        if not isinstance(arguments, dict):
            arguments = {}

        try:
            result = tool.handler(arguments)

        except Exception as error:
            return json.dumps({
                "error": str(error)
            })

        if not isinstance(result, str):
            result = json.dumps(
                result,
                ensure_ascii=False
            )

        return result


# --------------------------------------------------
# ACCESS RULES (mirrors api/routes.get_accessible_ticket)
# --------------------------------------------------

def find_accessible_ticket(manager, ticket_id, user):

    ticket = manager.get_ticket(ticket_id)

    if ticket is None:
        return None

    if user.role == UserRole.ADMIN:
        return ticket

    if user.role == UserRole.AGENT:
        if (
            ticket.assigned_agent is not None
            and ticket.assigned_agent.agent_id
            == user.agent_id
        ):
            return ticket

    elif user.role == UserRole.CUSTOMER:
        if ticket.customer.customer_id == user.customer_id:
            return ticket

    return None


def scope_for(user):
    """Pagination scope that keeps users inside their own data."""

    if user.role == UserRole.CUSTOMER:
        return {"customer_id": user.customer_id}

    if user.role == UserRole.AGENT:
        return {"assigned_agent_id": user.agent_id}

    return {}


# --------------------------------------------------
# TICKET TOOLS
# --------------------------------------------------

TICKET_ID_PARAMETER = {
    "type": "object",
    "properties": {
        "ticket_id": {
            "type": "integer",
            "description": "Numeric ID of the ticket."
        }
    },
    "required": ["ticket_id"]
}


SEARCH_PARAMETER = {
    "type": "object",
    "properties": {
        "keyword": {
            "type": "string",
            "description": (
                "Optional text to search for in subject, "
                "description and customer name."
            )
        },
        "status": {
            "type": "string",
            "enum": [
                status.value for status in TicketStatus
            ],
            "description": "Optional status filter."
        },
        "priority": {
            "type": "string",
            "enum": [
                priority.value for priority in TicketPriority
            ],
            "description": "Optional priority filter."
        },
        "page": {
            "type": "integer",
            "description": "Page number, starting at 1."
        },
        "page_size": {
            "type": "integer",
            "description": "Results per page, maximum 100."
        }
    },
    "required": []
}


def build_ticket_tools(manager, user) -> ToolRegistry:

    registry = ToolRegistry()

    def handle_get_ticket(arguments):

        ticket_id = arguments.get("ticket_id")

        if not isinstance(ticket_id, int) or isinstance(
            ticket_id, bool
        ):
            return {
                "error": "ticket_id must be an integer."
            }

        ticket = find_accessible_ticket(
            manager,
            ticket_id,
            user
        )

        if ticket is None:
            return {
                "error": (
                    f"Ticket {ticket_id} was not found "
                    f"or is not accessible to you."
                )
            }

        return ticket.get_details()

    def handle_search_tickets(arguments):

        keyword = arguments.get("keyword")

        if keyword is not None:
            if not isinstance(keyword, str):
                return {
                    "error": "keyword must be a string."
                }

            keyword = keyword.strip() or None

        ticket_status = None
        priority = None

        raw_status = arguments.get("status")

        if raw_status is not None:
            try:
                ticket_status = TicketStatus(raw_status)

            except ValueError:
                return {
                    "error": f"Unknown status: {raw_status}"
                }

        raw_priority = arguments.get("priority")

        if raw_priority is not None:
            try:
                priority = TicketPriority(raw_priority)

            except ValueError:
                return {
                    "error": (
                        f"Unknown priority: {raw_priority}"
                    )
                }

        page = arguments.get("page", 1)
        page_size = arguments.get("page_size", 10)

        if not isinstance(page, int) or isinstance(
            page, bool
        ) or page < 1:
            return {"error": "page must be a positive integer."}

        if not isinstance(page_size, int) or isinstance(
            page_size, bool
        ) or page_size < 1 or page_size > 100:
            return {
                "error": (
                    "page_size must be an integer "
                    "between 1 and 100."
                )
            }

        result = manager.get_ticket_page(
            ticket_status=ticket_status,
            priority=priority,
            keyword=keyword,
            page=page,
            page_size=page_size,
            **scope_for(user)
        )

        return {
            "items": [
                ticket.get_details()
                for ticket in result["items"]
            ],
            "total": result["total"],
            "page": result["page"],
            "page_size": result["page_size"],
            "total_pages": result["total_pages"]
        }

    registry.register(
        name="get_ticket",
        description=(
            "Fetch a single ticket by its numeric ID. "
            "Returns an error if the ticket does not exist "
            "or the current user is not allowed to see it."
        ),
        parameters=TICKET_ID_PARAMETER,
        handler=handle_get_ticket
    )

    registry.register(
        name="search_tickets",
        description=(
            "Search and filter tickets with pagination. "
            "Results are automatically limited to the tickets "
            "the current user is allowed to see."
        ),
        parameters=SEARCH_PARAMETER,
        handler=handle_search_tickets
    )

    return registry
