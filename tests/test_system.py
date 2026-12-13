
import tempfile
import unittest

from pathlib import Path

from models.customer import Customer
from models.support_agent import SupportAgent
from models.ticket import Ticket
from models.enums import TicketStatus, TicketPriority

from services.ticket_manager import TicketManager
from storage.json_storage import JSONStorage

from utils.validators import (
    validate_positive_integer,
    validate_non_empty_string,
    validate_email
)

from utils.exceptions import (
    InvalidInputError,
    InvalidObjectTypeError,
    TicketNotFoundError,
    DuplicateTicketError,
    InvalidTicketOperationError
)


# --------------------------------------------------
# TEST DATA HELPERS
# --------------------------------------------------

def create_customer(customer_id=101):
    return Customer(
        customer_id=customer_id,
        full_name="Ali Ahmadi",
        email="ali@example.com"
    )


def create_agent(agent_id=201):
    return SupportAgent(
        agent_id=agent_id,
        full_name="Sara Mohammadi",
        email="sara@novastore.com",
        department="Technical Support"
    )


def create_ticket(ticket_id=1001):
    return Ticket(
        ticket_id=ticket_id,
        customer=create_customer(),
        subject="Payment Problem",
        description="Payment was deducted but order was not registered.",
        priority=TicketPriority.HIGH
    )


# --------------------------------------------------
# VALIDATION TESTS
# --------------------------------------------------

class ValidationTests(unittest.TestCase):

    def test_positive_integer_accepts_valid_value(self):
        result = validate_positive_integer(10)

        self.assertEqual(result, 10)

    def test_positive_integer_rejects_zero(self):
        with self.assertRaises(InvalidInputError):
            validate_positive_integer(0)

    def test_positive_integer_rejects_negative_value(self):
        with self.assertRaises(InvalidInputError):
            validate_positive_integer(-5)

    def test_positive_integer_rejects_string(self):
        with self.assertRaises(InvalidObjectTypeError):
            validate_positive_integer("10")

    def test_positive_integer_rejects_boolean(self):
        with self.assertRaises(InvalidObjectTypeError):
            validate_positive_integer(True)

    def test_non_empty_string_removes_extra_spaces(self):
        result = validate_non_empty_string(
            "  NovaStore  ",
            "Name"
        )

        self.assertEqual(result, "NovaStore")

    def test_non_empty_string_rejects_empty_value(self):
        with self.assertRaises(InvalidInputError):
            validate_non_empty_string("   ", "Name")

    def test_email_returns_lowercase(self):
        result = validate_email("ALI@EXAMPLE.COM")

        self.assertEqual(result, "ali@example.com")

    def test_email_rejects_invalid_address(self):
        with self.assertRaises(InvalidInputError):
            validate_email("invalid-email")


# --------------------------------------------------
# TICKET MODEL TESTS
# --------------------------------------------------

class TicketModelTests(unittest.TestCase):

    def setUp(self):
        self.ticket = create_ticket()

    def test_ticket_has_default_open_status(self):
        self.assertEqual(
            self.ticket.status,
            TicketStatus.OPEN
        )

    def test_ticket_has_correct_priority(self):
        self.assertEqual(
            self.ticket.priority,
            TicketPriority.HIGH
        )

    def test_valid_status_transition(self):
        self.ticket.update_status(TicketStatus.IN_PROGRESS)

        self.assertEqual(
            self.ticket.status,
            TicketStatus.IN_PROGRESS
        )

    def test_invalid_status_transition(self):
        with self.assertRaises(InvalidTicketOperationError):
            self.ticket.update_status(TicketStatus.RESOLVED)

    def test_closed_ticket_cannot_be_reopened(self):
        self.ticket.update_status(TicketStatus.CLOSED)

        with self.assertRaises(InvalidTicketOperationError):
            self.ticket.update_status(TicketStatus.OPEN)

    def test_priority_can_be_changed(self):
        self.ticket.change_priority(TicketPriority.URGENT)

        self.assertEqual(
            self.ticket.priority,
            TicketPriority.URGENT
        )

    def test_closed_ticket_priority_cannot_be_changed(self):
        self.ticket.update_status(TicketStatus.CLOSED)

        with self.assertRaises(InvalidTicketOperationError):
            self.ticket.change_priority(TicketPriority.LOW)

    def test_agent_can_be_assigned(self):
        agent = create_agent()

        self.ticket.assign_agent(agent)

        self.assertEqual(
            self.ticket.assigned_agent,
            agent
        )

    def test_closed_ticket_cannot_be_assigned(self):
        self.ticket.update_status(TicketStatus.CLOSED)

        with self.assertRaises(InvalidTicketOperationError):
            self.ticket.assign_agent(create_agent())


# --------------------------------------------------
# TICKET MANAGER TESTS
# --------------------------------------------------

class TicketManagerTests(unittest.TestCase):

    def setUp(self):
        self.manager = TicketManager()

        self.ticket1 = create_ticket(1001)
        self.ticket2 = create_ticket(1002)

        self.manager.add_ticket(self.ticket1)
        self.manager.add_ticket(self.ticket2)

    def test_add_ticket(self):
        self.assertEqual(
            self.manager.get_ticket_count(),
            2
        )

    def test_duplicate_ticket_is_rejected(self):
        duplicate = create_ticket(1001)

        with self.assertRaises(DuplicateTicketError):
            self.manager.add_ticket(duplicate)

    def test_get_ticket_by_id(self):
        result = self.manager.get_ticket(1001)

        self.assertEqual(result.ticket_id, 1001)

    def test_missing_ticket_returns_none(self):
        result = self.manager.get_ticket(9999)

        self.assertIsNone(result)

    def test_get_all_tickets_returns_copy(self):
        tickets = self.manager.get_all_tickets()

        tickets.clear()

        self.assertEqual(
            self.manager.get_ticket_count(),
            2
        )

    def test_delete_ticket(self):
        self.manager.delete_ticket(1001)

        self.assertEqual(
            self.manager.get_ticket_count(),
            1
        )

    def test_delete_missing_ticket_raises_error(self):
        with self.assertRaises(TicketNotFoundError):
            self.manager.delete_ticket(9999)

    def test_filter_by_priority(self):
        results = self.manager.filter_by_priority(
            TicketPriority.HIGH
        )

        self.assertEqual(len(results), 2)

    def test_filter_by_status(self):
        self.ticket1.update_status(TicketStatus.IN_PROGRESS)

        results = self.manager.filter_by_status(
            TicketStatus.IN_PROGRESS
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].ticket_id, 1001)

    def test_search_tickets(self):
        results = self.manager.search_tickets("Payment")

        self.assertEqual(len(results), 2)

    def test_search_rejects_empty_keyword(self):
        with self.assertRaises(InvalidInputError):
            self.manager.search_tickets("   ")


# --------------------------------------------------
# JSON STORAGE TESTS
# --------------------------------------------------

class JSONStorageTests(unittest.TestCase):

    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()

        self.file_path = (
            Path(self.temp_directory.name) / "tickets.json"
        )

        self.storage = JSONStorage(
            file_path=self.file_path
        )

        self.manager = TicketManager()

    def tearDown(self):
        self.temp_directory.cleanup()

    def test_missing_file_returns_empty_list(self):
        result = self.storage.load()

        self.assertEqual(result, [])

    def test_save_and_load_ticket(self):
        customer = create_customer()
        agent = create_agent()

        ticket = Ticket(
            ticket_id=1001,
            customer=customer,
            subject="Payment Problem",
            description="Payment was deducted.",
            priority=TicketPriority.URGENT
        )

        ticket.assign_agent(agent)
        ticket.update_status(TicketStatus.IN_PROGRESS)

        self.manager.add_ticket(ticket)

        self.manager.save_to_storage(self.storage)

        loaded_manager = TicketManager()
        loaded_manager.load_from_storage(self.storage)

        restored_ticket = loaded_manager.get_ticket(1001)

        self.assertIsNotNone(restored_ticket)

        self.assertEqual(
            restored_ticket.customer.full_name,
            "Ali Ahmadi"
        )

        self.assertEqual(
            restored_ticket.status,
            TicketStatus.IN_PROGRESS
        )

        self.assertEqual(
            restored_ticket.priority,
            TicketPriority.URGENT
        )

        self.assertEqual(
            restored_ticket.assigned_agent.full_name,
            "Sara Mohammadi"
        )

    def test_saved_closed_ticket_can_be_restored(self):
        ticket = create_ticket()

        ticket.update_status(TicketStatus.CLOSED)

        self.manager.add_ticket(ticket)
        self.manager.save_to_storage(self.storage)

        loaded_manager = TicketManager()
        loaded_manager.load_from_storage(self.storage)

        restored_ticket = loaded_manager.get_ticket(1001)

        self.assertEqual(
            restored_ticket.status,
            TicketStatus.CLOSED
        )

    def test_save_rejects_non_list(self):
        with self.assertRaises(InvalidObjectTypeError):
            self.storage.save("invalid data")

    def test_load_rejects_invalid_json_structure(self):
        self.file_path.write_text(
            '{"ticket_id": 1001}',
            encoding="utf-8"
        )

        with self.assertRaises(ValueError):
            self.storage.load()


# --------------------------------------------------
# TEST ENTRY POINT
# --------------------------------------------------

if __name__ == "__main__":
    unittest.main()
