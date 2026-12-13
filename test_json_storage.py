
from services.ticket_manager import TicketManager
from storage.json_storage import JSONStorage

from models.customer import Customer
from models.support_agent import SupportAgent
from models.enums import TicketStatus, TicketPriority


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


# Creating support agent
agent1 = SupportAgent(
    agent_id=201,
    full_name="Sara",
    email="sara@novastore.com",
    department="Technical Support"
)


# Creating TicketManager and JSONStorage
manager = TicketManager()
storage = JSONStorage()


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


print("Assigning agent to ticket 1")
manager.assign_agent(1001, agent1)


print("Updating ticket 1 status")
ticket1.update_status(TicketStatus.IN_PROGRESS)


print("Closing ticket 2")
ticket2.update_status(TicketStatus.CLOSED)


print("--------------------")
print("SAVING TICKETS")

manager.save_to_storage(storage)

print("Tickets saved successfully.")

print("--------------------")
print("CHECKING SAVED DATA")

with storage.file_path.open("r", encoding="utf-8") as file:
    print(file.read())

print("--------------------")
print("CREATING A NEW MANAGER")

new_manager = TicketManager()

print("Tickets before loading:", new_manager.get_ticket_count())


print("--------------------")
print("LOADING TICKETS")

new_manager.load_from_storage(storage)

print("Tickets after loading:", new_manager.get_ticket_count())


print("--------------------")
print("RESTORED TICKET DETAILS")

for ticket in new_manager.get_all_tickets():
    print(ticket.get_details())


print("--------------------")
print("CHECKING RESTORED RELATIONSHIPS")

restored_ticket1 = new_manager.get_ticket(1001)
restored_ticket2 = new_manager.get_ticket(1002)

print("Ticket 1001 Customer:", restored_ticket1.customer.full_name)
print("Ticket 1001 Agent:", restored_ticket1.assigned_agent.full_name)
print("Ticket 1001 Status:", restored_ticket1.status.value)

print("Ticket 1002 Customer:", restored_ticket2.customer.full_name)
print("Ticket 1002 Agent:", restored_ticket2.assigned_agent)
print("Ticket 1002 Status:", restored_ticket2.status.value)


print("--------------------")
print("JSON STORAGE TEST COMPLETED")
