
from models.ticket import Ticket
from models.customer import Customer
from models.support_agent import SupportAgent
from models.enums import TicketStatus, TicketPriority
from utils.exceptions import InvalidTicketOperationError

# Creating a customer
customer = Customer(
    customer_id=101,
    full_name="Ali",
    email="ali@example.com"
)


# Creating a support agent
agent = SupportAgent(
    agent_id=201,
    full_name="Sara",
    email="sara@novastore.com",
    department="Technical Support"
)


# Creating a ticket
ticket = Ticket(
    ticket_id=1001,
    customer=customer,
    subject="Payment Problem",
    description="Payment was deducted but order was not registered.",
    priority=TicketPriority.HIGH
)


print("INITIAL TICKET")
print(ticket.get_details())

print("--------------------")


print("ASSIGNING SUPPORT AGENT")
ticket.assign_agent(agent)
print("Assigned Agent:", ticket.assigned_agent.full_name)

print("--------------------")


print("UPDATING STATUS")
ticket.update_status(TicketStatus.IN_PROGRESS)
print("Current Status:", ticket.status.value)

print("--------------------")


print("CHANGING PRIORITY")
ticket.change_priority(TicketPriority.URGENT)
print("Current Priority:", ticket.priority.value)

print("--------------------")


print("RESOLVING TICKET")
ticket.update_status(TicketStatus.RESOLVED)
print("Current Status:", ticket.status.value)

print("--------------------")


print("CLOSING TICKET")
ticket.update_status(TicketStatus.CLOSED)
print("Current Status:", ticket.status.value)

print("--------------------")


print("FINAL TICKET DETAILS")
print(ticket.get_details())

print("--------------------")
print("TESTING INVALID OPERATIONS")


try:
    ticket.update_status(TicketStatus.OPEN)
except InvalidTicketOperationError as error:
    print("Expected Error:", error)


try:
    ticket.change_priority(TicketPriority.LOW)
except InvalidTicketOperationError as error:
    print("Expected Error:", error)


try:
    ticket.assign_agent(agent)
except InvalidTicketOperationError as error:
    print("Expected Error:", error)


try:
    ticket.status = TicketStatus.OPEN
except AttributeError as error:
    print("Expected Error:", error)


print("--------------------")
print("TESTING INVALID OBJECT TYPES")


try:
    Ticket(
        ticket_id=1002,
        customer="Ali",
        subject="Test Subject",
        description="Test Description"
    )
except TypeError as error:
    print("Expected Error:", error)
