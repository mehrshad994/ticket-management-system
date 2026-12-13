
from services.ticket_manager import TicketManager
from storage.sqlite_storage import SQLiteStorage

from models.customer import Customer
from models.support_agent import SupportAgent
from models.enums import TicketStatus, TicketPriority

from utils.exceptions import TicketManagementError
from config.settings import load_settings
from utils.logger import setup_logger
import logging

logger = logging.getLogger("novastore")

# --------------------------------------------------
# INPUT HELPERS
# --------------------------------------------------


def read_non_empty(prompt):
    while True:
        value = input(prompt).strip()

        if value:
            return value

        print("Input cannot be empty.")


def read_positive_integer(prompt):
    while True:
        value = input(prompt).strip()

        try:
            number = int(value)

            if number <= 0:
                print("Please enter a number greater than zero.")
                continue

            return number

        except ValueError:
            print("Please enter a valid integer.")


def choose_enum(enum_class, title):
    options = list(enum_class)

    print(f"\n{title}")

    for index, option in enumerate(options, start=1):
        print(f"{index}. {option.value}")

    while True:
        choice = read_positive_integer("Select an option: ")

        if 1 <= choice <= len(options):
            return options[choice - 1]

        print("Invalid option. Try again.")


def confirm_action(prompt):
    while True:
        answer = input(f"{prompt} (y/n): ").strip().lower()

        if answer == "y":
            return True

        if answer == "n":
            return False

        print("Please enter y or n.")


# --------------------------------------------------
# DISPLAY FUNCTIONS
# --------------------------------------------------

def display_ticket(ticket):
    details = ticket.get_details()

    print("\n" + "=" * 45)
    print(f"Ticket ID: {details['ticket_id']}")
    print(f"Customer: {details['customer']['full_name']}")
    print(f"Customer Email: {details['customer']['email']}")
    print(f"Subject: {details['subject']}")
    print(f"Description: {details['description']}")
    print(f"Priority: {details['priority']}")
    print(f"Status: {details['status']}")

    agent = details["assigned_agent"]

    if agent is not None:
        print(f"Assigned Agent: {agent['full_name']}")
        print(f"Agent Department: {agent['department']}")
    else:
        print("Assigned Agent: Not assigned")

    print("=" * 45)


def display_all_tickets(manager):
    tickets = manager.get_all_tickets()

    if not tickets:
        print("\nNo tickets found.")
        return

    print(f"\nTotal Tickets: {len(tickets)}")

    for ticket in tickets:
        display_ticket(ticket)


# --------------------------------------------------
# TICKET OPERATIONS
# --------------------------------------------------

def create_ticket(manager):
    print("\n--- CREATE NEW TICKET ---")

    ticket_id = read_positive_integer("Ticket ID: ")

    print("\nCustomer Information")

    customer_id = read_positive_integer("Customer ID: ")
    customer_name = read_non_empty("Customer Name: ")
    customer_email = read_non_empty("Customer Email: ")

    customer = Customer(
        customer_id=customer_id,
        full_name=customer_name,
        email=customer_email
    )

    subject = read_non_empty("Subject: ")
    description = read_non_empty("Description: ")

    priority = choose_enum(
        TicketPriority,
        "Select Ticket Priority"
    )

    ticket = manager.create_ticket(
        ticket_id=ticket_id,
        customer=customer,
        subject=subject,
        description=description,
        priority=priority
    )

    logger.info(
        "Ticket %s created for customer %s",
        ticket.ticket_id,
        customer.customer_id
    )

    print("\nTicket created successfully.")
    display_ticket(ticket)


def view_ticket(manager):
    print("\n--- VIEW TICKET ---")

    ticket_id = read_positive_integer("Enter Ticket ID: ")
    ticket = manager.get_ticket(ticket_id)

    if ticket is None:
        print("Ticket not found.")
        return

    display_ticket(ticket)


def search_tickets(manager):
    print("\n--- SEARCH TICKETS ---")

    keyword = read_non_empty("Enter search keyword: ")
    results = manager.search_tickets(keyword)

    if not results:
        print("No matching tickets found.")
        return

    print(f"\nFound {len(results)} matching ticket(s).")

    for ticket in results:
        display_ticket(ticket)


def filter_tickets(manager):
    print("\n--- FILTER TICKETS ---")
    print("1. Filter by Status")
    print("2. Filter by Priority")

    choice = read_positive_integer("Select an option: ")

    if choice == 1:
        selected_status = choose_enum(
            TicketStatus,
            "Select Ticket Status"
        )

        results = manager.filter_by_status(selected_status)

    elif choice == 2:
        selected_priority = choose_enum(
            TicketPriority,
            "Select Ticket Priority"
        )

        results = manager.filter_by_priority(selected_priority)

    else:
        print("Invalid option.")
        return

    if not results:
        print("\nNo tickets match this filter.")
        return

    print(f"\nFound {len(results)} ticket(s).")

    for ticket in results:
        display_ticket(ticket)


def update_ticket_status(manager):
    print("\n--- UPDATE TICKET STATUS ---")

    ticket_id = read_positive_integer("Enter Ticket ID: ")
    ticket = manager.get_ticket(ticket_id)

    if ticket is None:
        print("Ticket not found.")
        return

    print(f"Current Status: {ticket.status.value}")

    new_status = choose_enum(
        TicketStatus,
        "Select New Status"
    )

    ticket = manager.update_ticket_status(
        ticket_id,
        new_status
    )
    logger.info(
        "Ticket %s status changed to %s",
        ticket.ticket_id,
        new_status.value
    )

    print("\nTicket status updated successfully.")
    display_ticket(ticket)


def change_ticket_priority(manager):
    print("\n--- CHANGE TICKET PRIORITY ---")

    ticket_id = read_positive_integer("Enter Ticket ID: ")
    ticket = manager.get_ticket(ticket_id)

    if ticket is None:
        print("Ticket not found.")
        return

    print(f"Current Priority: {ticket.priority.value}")

    new_priority = choose_enum(
        TicketPriority,
        "Select New Priority"
    )

    ticket = manager.change_ticket_priority(
        ticket_id,
        new_priority
    )
    logger.info(
        "Ticket %s priority changed to %s",
        ticket.ticket_id,
        new_priority.value
    )

    print("\nTicket priority updated successfully.")
    display_ticket(ticket)


def assign_support_agent(manager):
    print("\n--- ASSIGN SUPPORT AGENT ---")

    ticket_id = read_positive_integer("Enter Ticket ID: ")
    ticket = manager.get_ticket(ticket_id)

    if ticket is None:
        print("Ticket not found.")
        return

    print("\nSupport Agent Information")

    agent_id = read_positive_integer("Agent ID: ")
    agent_name = read_non_empty("Agent Name: ")
    agent_email = read_non_empty("Agent Email: ")
    department = read_non_empty("Department: ")

    agent = SupportAgent(
        agent_id=agent_id,
        full_name=agent_name,
        email=agent_email,
        department=department
    )

    ticket = manager.assign_agent(
        ticket_id,
        agent
    )
    logger.info(
        "Agent %s assigned to ticket %s",
        agent.agent_id,
        ticket_id
    )

    print("\nSupport agent assigned successfully.")
    display_ticket(ticket)


def delete_ticket(manager):
    print("\n--- DELETE TICKET ---")

    ticket_id = read_positive_integer("Enter Ticket ID: ")
    ticket = manager.get_ticket(ticket_id)

    if ticket is None:
        print("Ticket not found.")
        return

    display_ticket(ticket)

    if not confirm_action("Are you sure you want to delete this ticket?"):
        print("Deletion cancelled.")
        return

    manager.delete_ticket(ticket_id)
    logger.info(
        "Ticket %s deleted",
        ticket_id
    )

    print("\nTicket deleted successfully.")


# --------------------------------------------------
# MAIN MENU
# --------------------------------------------------

def display_menu():
    print("\n")
    print("=" * 45)
    print("          NOVASTORE SUPPORT SYSTEM")
    print("=" * 45)

    print("1. Create New Ticket")
    print("2. View All Tickets")
    print("3. View Ticket by ID")
    print("4. Search Tickets")
    print("5. Filter Tickets")
    print("6. Update Ticket Status")
    print("7. Change Ticket Priority")
    print("8. Assign Support Agent")
    print("9. Delete Ticket")
    print("0. Exit")

    print("=" * 45)


def main():

    try:
        settings = load_settings()

        logger = setup_logger(
            settings["logging"]
        )

        storage = SQLiteStorage(
            file_path=settings["storage"]["file_path"]
        )

        manager = TicketManager(
            repository=storage
        )

        logger.info("Application started")

        print("Starting NovaStore Support System...")

        logger.info(
            "%s ticket(s) available",
            manager.get_ticket_count()
        )

        print(
            f"{manager.get_ticket_count()} "
            "ticket(s) available."
        )

        while True:
            display_menu()

            choice = input("Select an option: ").strip()

            try:
                if choice == "1":
                    create_ticket(manager, storage)

                elif choice == "2":
                    display_all_tickets(manager)

                elif choice == "3":
                    view_ticket(manager)

                elif choice == "4":
                    search_tickets(manager)

                elif choice == "5":
                    filter_tickets(manager)

                elif choice == "6":
                    update_ticket_status(manager, storage)

                elif choice == "7":
                    change_ticket_priority(manager, storage)

                elif choice == "8":
                    assign_support_agent(manager, storage)

                elif choice == "9":
                    delete_ticket(manager, storage)

                elif choice == "0":
                    logger.info("Application stopped")

                    print(
                        "\nExiting NovaStore Support System..."
                    )

                    print("Goodbye!")
                    break

                else:
                    logger.warning(
                        "Invalid menu option entered: %s",
                        choice
                    )

                    print(
                        "\nInvalid menu option. Try again."
                    )

            except TicketManagementError as error:
                logger.warning(
                    "Operation failed: %s",
                    error,
                    exc_info=True
                )

                print(f"\nOperation failed: {error}")

            except (OSError, ValueError) as error:
                logger.exception(
                    "Unexpected operation error"
                )

                print(f"\nAn error occurred: {error}")

    except (OSError, ValueError, TypeError) as error:
        print("\nApplication could not start.")
        print(f"Error: {error}")


if __name__ == "__main__":
    main()
