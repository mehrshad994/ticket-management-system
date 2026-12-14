
import pytest

from models.customer import Customer
from models.enums import UserRole, TicketPriority
from models.user import User

from services.ticket_manager import TicketManager

from ai.agent import TicketAgent
from ai.client import LLMResponse, ToolCall


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

class FakeLLMClient:
    """Returns scripted responses and records every call."""

    model = "fake-model"

    def __init__(self, responses):

        self._responses = list(responses)
        self.calls = []

    def chat(self, messages, tools=None, **kwargs):

        self.calls.append({
            "messages": list(messages),
            "tools": tools or [],
            "kwargs": kwargs
        })

        if not self._responses:
            raise AssertionError(
                "FakeLLMClient ran out of scripted responses."
            )

        return self._responses.pop(0)


def build_manager():

    manager = TicketManager()

    customer = Customer(
        customer_id=1,
        full_name="Sara Ahmadi",
        email="sara@example.com"
    )

    manager.create_ticket(
        ticket_id=1,
        customer=customer,
        subject="Refund not received",
        description="I paid twice last week.",
        priority=TicketPriority.HIGH
    )

    return manager


def admin_user():

    return User(
        user_id=1,
        full_name="Test Admin",
        email="admin@example.com",
        password_hash="hashed",
        role=UserRole.ADMIN
    )


def customer_user(customer_id=2):

    return User(
        user_id=2,
        full_name="Other Customer",
        email="other@example.com",
        password_hash="hashed",
        role=UserRole.CUSTOMER,
        customer_id=customer_id
    )


def tool_call_response(name, arguments):

    return LLMResponse(
        content=None,
        model="fake-model",
        tool_calls=[
            ToolCall(
                id="call_1",
                name=name,
                arguments=arguments
            )
        ],
        input_tokens=10,
        output_tokens=5
    )


# --------------------------------------------------
# BASIC LOOP
# --------------------------------------------------

def test_agent_answers_without_tools():

    client = FakeLLMClient([
        LLMResponse(
            content="The ticket is open.",
            model="fake-model",
            input_tokens=10,
            output_tokens=5
        )
    ])

    agent = TicketAgent(
        client=client,
        manager=build_manager(),
        user=admin_user()
    )

    result = agent.run("Summarize this ticket.")

    assert result.content == "The ticket is open."
    assert result.steps == 1
    assert result.stopped_reason == "completed"
    assert result.tool_executions == []
    assert result.input_tokens == 10
    assert result.output_tokens == 5
    assert result.latency_ms >= 0

    # The model was offered the ticket tools.
    tool_names = [
        spec["function"]["name"]
        for spec in client.calls[0]["tools"]
    ]

    assert "get_ticket" in tool_names
    assert "search_tickets" in tool_names


def test_agent_rejects_empty_instruction():

    agent = TicketAgent(
        client=FakeLLMClient([]),
        manager=build_manager(),
        user=admin_user()
    )

    with pytest.raises(ValueError):
        agent.run("   ")


def test_agent_rejects_invalid_max_steps():

    with pytest.raises(ValueError):
        TicketAgent(
            client=FakeLLMClient([]),
            manager=build_manager(),
            user=admin_user(),
            max_steps=0
        )


# --------------------------------------------------
# TOOL EXECUTION
# --------------------------------------------------

def test_agent_executes_get_ticket_tool():

    client = FakeLLMClient([
        tool_call_response(
            "get_ticket",
            {"ticket_id": 1}
        ),
        LLMResponse(
            content="The customer wants a refund.",
            model="fake-model"
        )
    ])

    agent = TicketAgent(
        client=client,
        manager=build_manager(),
        user=admin_user()
    )

    result = agent.run("What is ticket 1 about?")

    assert result.stopped_reason == "completed"
    assert result.steps == 2
    assert result.content == "The customer wants a refund."

    assert len(result.tool_executions) == 1

    execution = result.tool_executions[0]

    assert execution.name == "get_ticket"
    assert execution.arguments == {"ticket_id": 1}
    assert "Refund not received" in execution.result

    # The tool result was fed back to the model.
    second_call_messages = client.calls[1]["messages"]

    tool_messages = [
        message for message in second_call_messages
        if message["role"] == "tool"
    ]

    assert len(tool_messages) == 1
    assert "Refund not received" in tool_messages[0]["content"]


def test_agent_reports_unknown_tool():

    client = FakeLLMClient([
        tool_call_response(
            "drop_all_tables",
            {}
        ),
        LLMResponse(
            content="That tool does not exist.",
            model="fake-model"
        )
    ])

    agent = TicketAgent(
        client=client,
        manager=build_manager(),
        user=admin_user()
    )

    result = agent.run("Drop everything.")

    execution = result.tool_executions[0]

    assert "Unknown tool" in execution.result


def test_agent_stops_at_max_steps():

    responses = [
        tool_call_response(
            "get_ticket",
            {"ticket_id": 1}
        )
        for _ in range(5)
    ]

    client = FakeLLMClient(responses)

    agent = TicketAgent(
        client=client,
        manager=build_manager(),
        user=admin_user(),
        max_steps=2
    )

    result = agent.run("Keep calling tools forever.")

    assert result.stopped_reason == "max_steps"
    assert result.steps == 2
    assert result.content is None
    assert len(result.tool_executions) == 2
    assert len(client.calls) == 2


# --------------------------------------------------
# AUTHORIZATION THROUGH TOOLS
# --------------------------------------------------

def test_customer_cannot_read_another_customers_ticket():

    manager = build_manager()

    client = FakeLLMClient([
        tool_call_response(
            "get_ticket",
            {"ticket_id": 1}
        ),
        LLMResponse(
            content="You are not allowed to see it.",
            model="fake-model"
        )
    ])

    agent = TicketAgent(
        client=client,
        manager=manager,
        user=customer_user(customer_id=999)
    )

    result = agent.run("Read ticket 1.")

    execution = result.tool_executions[0]

    assert "not found" in execution.result
    assert "Refund not received" not in execution.result


def test_customer_can_read_own_ticket():

    manager = build_manager()

    client = FakeLLMClient([
        tool_call_response(
            "get_ticket",
            {"ticket_id": 1}
        ),
        LLMResponse(
            content="It is your refund ticket.",
            model="fake-model"
        )
    ])

    agent = TicketAgent(
        client=client,
        manager=manager,
        user=customer_user(customer_id=1)
    )

    agent.run("Read ticket 1.")

    execution = client.calls[1]["messages"][-1]

    assert execution["role"] == "tool"
    assert "Refund not received" in execution["content"]
