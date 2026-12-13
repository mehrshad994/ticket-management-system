
from services.ticket_manager import TicketManager
from models.customer import Customer
from models.support_agent import SupportAgent
from models.enums import TicketStatus, TicketPriority
from utils.exceptions import (
    DuplicateTicketError,
    TicketNotFoundError
)

# Creating customers
customer1 = Customer(
    customer_id=101,
    full_name="Ali",
    email="ali@example.com"
)

customer2 = Customer(
    customer_id=102,
    full_name="Reza",
    email="reza@example.com"
)


# Creating support agents
agent1 = SupportAgent(
    agent_id=201,
    full_name="Sara",
    email="sara@novastore.com",
    department="Technical Support"
)


# Creating TicketManager
manager = TicketManager()


print("CREATING TICKETS")

ticket1 = manager.create_ticket(
    ticket_id=1001,
    customer=customer1,
    subject="Payment Problem",
    description="Payment was deducted but order was not registered.",
    priority=TicketPriority.HIGH
)

ticket2 = manager.create_ticket(
    ticket_id=1002,
    customer=customer2,
    subject="Order Delay",
    description="My order has not arrived yet.",
    priority=TicketPriority.MEDIUM
)

ticket3 = manager.create_ticket(
    ticket_id=1003,
    customer=customer1,
    subject="Login Problem",
    description="I cannot log in to my account.",
    priority=TicketPriority.URGENT
)

print("Created Tickets:", manager.get_ticket_count())

print("--------------------")


print("ASSIGNING AGENT")

manager.assign_agent(1001, agent1)

print("Assigned Agent:", ticket1.assigned_agent.full_name)

print("--------------------")


print("UPDATING TICKET STATUS")

ticket1.update_status(TicketStatus.IN_PROGRESS)
ticket3.update_status(TicketStatus.IN_PROGRESS)

print("Ticket 1001:", ticket1.status.value)
print("Ticket 1003:", ticket3.status.value)

print("--------------------")


print("GETTING TICKET BY ID")

found_ticket = manager.get_ticket(1002)

if found_ticket is not None:
    print(found_ticket.get_details())

print("--------------------")


print("FILTERING BY STATUS")

open_tickets = manager.filter_by_status(TicketStatus.OPEN)

print("Open Tickets:", len(open_tickets))

for ticket in open_tickets:
    print(ticket.ticket_id, ticket.subject)

print("--------------------")


print("FILTERING BY PRIORITY")

urgent_tickets = manager.filter_by_priority(TicketPriority.URGENT)

print("Urgent Tickets:", len(urgent_tickets))

for ticket in urgent_tickets:
    print(ticket.ticket_id, ticket.subject)

print("--------------------")


print("SEARCHING TICKETS")

search_results = manager.search_tickets("payment")

print("Search Results:", len(search_results))

for ticket in search_results:
    print(ticket.ticket_id, ticket.subject)

print("--------------------")


print("TESTING DUPLICATE ID")

try:
    manager.create_ticket(
        ticket_id=1001,
        customer=customer2,
        subject="Duplicate Ticket",
        description="This ticket has a duplicate ID."
    )
except DuplicateTicketError as error:
    print("Expected Error:", error)

print("--------------------")


print("DELETING TICKET")

deleted_ticket = manager.delete_ticket(1002)

print("Deleted Ticket:", deleted_ticket.ticket_id)
print("Remaining Tickets:", manager.get_ticket_count())

print("--------------------")


print("TESTING NON-EXISTENT TICKET")

try:
    manager.delete_ticket(9999)
except TicketNotFoundError as error:
    print("Expected Error:", error)

print("--------------------")


print("FINAL TICKET LIST")

for ticket in manager.get_all_tickets():
    print(ticket.ticket_id, ticket.subject, ticket.status.value)

print("--------------------")
print("ALL TESTS COMPLETED")
