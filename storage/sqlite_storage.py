
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from repositories.base import TicketRepository

from models.ticket import Ticket
from models.customer import Customer
from models.support_agent import SupportAgent
from models.enums import TicketStatus, TicketPriority

from utils.exceptions import (
    InvalidObjectTypeError,
    DuplicateTicketError,
    TicketNotFoundError
)


class SQLiteStorage(TicketRepository):

    def __init__(self, file_path="data/novastore.db"):

        self.file_path = Path(file_path)

        self.file_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self._initialize_database()

    @contextmanager
    def _connect(self):

        connection = sqlite3.connect(
            self.file_path,
            timeout=10
        )

        connection.row_factory = sqlite3.Row

        connection.execute(
            "PRAGMA journal_mode = WAL"
        )

        connection.execute(
            "PRAGMA busy_timeout = 10000"
        )

        connection.execute(
            "PRAGMA foreign_keys = ON"
        )

        try:
            with connection:
                yield connection

        finally:
            connection.close()

    def _initialize_database(self):

        with self._connect() as connection:

            connection.executescript(
                """
            CREATE TABLE IF NOT EXISTS customers (
                customer_id INTEGER PRIMARY KEY,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS support_agents (
                agent_id INTEGER PRIMARY KEY,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                department TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                description TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                assigned_agent_id INTEGER,

                FOREIGN KEY (customer_id)
                    REFERENCES customers(customer_id),

                FOREIGN KEY (assigned_agent_id)
                    REFERENCES support_agents(agent_id),

                CHECK (
                    priority IN (
                        'Low',
                        'Medium',
                        'High',
                        'Urgent'
                    )
                ),

                CHECK (
                    status IN (
                        'Open',
                        'In Progress',
                        'Resolved',
                        'Closed'
                    )
                )
            );

            CREATE INDEX IF NOT EXISTS idx_tickets_status
            ON tickets(status);

            CREATE INDEX IF NOT EXISTS idx_tickets_priority
            ON tickets(priority);

            CREATE INDEX IF NOT EXISTS idx_tickets_status_priority
            ON tickets(status, priority);
            CREATE INDEX IF NOT EXISTS idx_tickets_customer_id
            ON tickets(customer_id);

            CREATE INDEX IF NOT EXISTS idx_tickets_assigned_agent_id
            ON tickets(assigned_agent_id);
            """
            )

    def _validate_ticket(self, ticket):

        if not isinstance(ticket, Ticket):
            raise InvalidObjectTypeError(
                "Only Ticket objects can be saved."
            )

    def get_customer_by_id(self, customer_id):

        with self._connect() as connection:

            row = connection.execute(
                """
            SELECT customer_id, full_name, email
            FROM customers
            WHERE customer_id = ?
            """,
                (customer_id,)
            ).fetchone()

        if row is None:
            return None

        return Customer(
            customer_id=row["customer_id"],
            full_name=row["full_name"],
            email=row["email"]
        )

    def add_customer(self, customer):

        if not isinstance(customer, Customer):
            raise InvalidObjectTypeError(
                "Only Customer objects can be saved."
            )

        with self._connect() as connection:

            connection.execute(
                """
            INSERT INTO customers (
                customer_id,
                full_name,
                email
            )
            VALUES (?, ?, ?)
            ON CONFLICT(customer_id) DO NOTHING
            """,
                (
                    customer.customer_id,
                    customer.full_name,
                    customer.email
                )
            )

        return self.get_customer_by_id(
            customer.customer_id
        )

    def get_support_agent_by_id(self, agent_id):

        with self._connect() as connection:

            row = connection.execute(
                """
            SELECT agent_id, full_name, email, department
            FROM support_agents
            WHERE agent_id = ?
            """,
                (agent_id,)
            ).fetchone()

        if row is None:
            return None

        return SupportAgent(
            agent_id=row["agent_id"],
            full_name=row["full_name"],
            email=row["email"],
            department=row["department"]
        )

    def add_support_agent(self, agent):

        if not isinstance(agent, SupportAgent):
            raise InvalidObjectTypeError(
                "Only SupportAgent objects can be saved."
            )

        with self._connect() as connection:

            connection.execute(
                """
            INSERT INTO support_agents (
                agent_id,
                full_name,
                email,
                department
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(agent_id) DO NOTHING
            """,
                (
                    agent.agent_id,
                    agent.full_name,
                    agent.email,
                    agent.department
                )
            )

        return self.get_support_agent_by_id(
            agent.agent_id
        )

    def _save_related_records(self, connection, ticket):

        customer = ticket.customer

        connection.execute(
            """
        INSERT INTO customers (
            customer_id,
            full_name,
            email
        )
        VALUES (?, ?, ?)
        ON CONFLICT(customer_id) DO NOTHING
        """,
            (
                customer.customer_id,
                customer.full_name,
                customer.email
            )
        )

        agent = ticket.assigned_agent

        if agent is not None:

            connection.execute(
                """
            INSERT INTO support_agents (
                agent_id,
                full_name,
                email,
                department
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(agent_id) DO NOTHING
            """,
                (
                    agent.agent_id,
                    agent.full_name,
                    agent.email,
                    agent.department
                )
            )

    def _ticket_to_database_values(self, ticket):

        return (
            ticket.customer.customer_id,
            ticket.subject,
            ticket.description,
            ticket.priority.value,
            ticket.status.value,
            (
                ticket.assigned_agent.agent_id
                if ticket.assigned_agent is not None
                else None
            )
        )

    def add(self, ticket):

        self._validate_ticket(ticket)

        try:
            with self._connect() as connection:

                self._save_related_records(
                    connection,
                    ticket
                )

                connection.execute(
                    """
                    INSERT INTO tickets (
                        ticket_id,
                        customer_id,
                        subject,
                        description,
                        priority,
                        status,
                        assigned_agent_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ticket.ticket_id,
                        *self._ticket_to_database_values(ticket)
                    )
                )

        except sqlite3.IntegrityError as error:

            if "tickets.ticket_id" in str(error):
                raise DuplicateTicketError(
                    f"Ticket with ID {ticket.ticket_id} already exists."
                ) from error

            raise

        return ticket

    def get_by_id(self, ticket_id):

        with self._connect() as connection:

            row = connection.execute(
                """
                SELECT
                    tickets.ticket_id,
                    tickets.subject,
                    tickets.description,
                    tickets.priority,
                    tickets.status,

                    customers.customer_id,
                    customers.full_name AS customer_name,
                    customers.email AS customer_email,

                    support_agents.agent_id,
                    support_agents.full_name AS agent_name,
                    support_agents.email AS agent_email,
                    support_agents.department AS agent_department

                FROM tickets

                INNER JOIN customers
                    ON tickets.customer_id = customers.customer_id

                LEFT JOIN support_agents
                    ON tickets.assigned_agent_id = support_agents.agent_id

                WHERE tickets.ticket_id = ?
                """,
                (ticket_id,)
            ).fetchone()

        if row is None:
            return None

        return self._row_to_ticket(row)

    def get_all(self):

        return self.load()

    def update(self, ticket):

        self._validate_ticket(ticket)

        try:
            with self._connect() as connection:

                existing = connection.execute(
                    """
                    SELECT ticket_id
                    FROM tickets
                    WHERE ticket_id = ?
                    """,
                    (ticket.ticket_id,)
                ).fetchone()

                if existing is None:
                    raise TicketNotFoundError(
                        f"Ticket with ID {ticket.ticket_id} was not found."
                    )

                self._save_related_records(
                    connection,
                    ticket
                )

                connection.execute(
                    """
                    UPDATE tickets
                    SET
                        customer_id = ?,
                        subject = ?,
                        description = ?,
                        priority = ?,
                        status = ?,
                        assigned_agent_id = ?
                    WHERE ticket_id = ?
                    """,
                    (
                        *self._ticket_to_database_values(ticket),
                        ticket.ticket_id
                    )
                )

        except sqlite3.IntegrityError:
            raise

        return ticket

    def delete(self, ticket_id):

        with self._connect() as connection:

            cursor = connection.execute(
                """
                DELETE FROM tickets
                WHERE ticket_id = ?
                """,
                (ticket_id,)
            )

            if cursor.rowcount == 0:
                raise TicketNotFoundError(
                    f"Ticket with ID {ticket_id} was not found."
                )

        return ticket_id

    def _row_to_ticket(self, row):

        customer = Customer(
            customer_id=row["customer_id"],
            full_name=row["customer_name"],
            email=row["customer_email"]
        )

        ticket = Ticket(
            ticket_id=row["ticket_id"],
            customer=customer,
            subject=row["subject"],
            description=row["description"],
            priority=TicketPriority(row["priority"]),
            status=TicketStatus(row["status"])
        )

        if row["agent_id"] is not None:

            ticket._assigned_agent = SupportAgent(
                agent_id=row["agent_id"],
                full_name=row["agent_name"],
                email=row["agent_email"],
                department=row["agent_department"]
            )

        return ticket

    def _fetch_tickets(self, where_clause="", parameters=()):

        query = """
            SELECT
                tickets.ticket_id,
                tickets.subject,
                tickets.description,
                tickets.priority,
                tickets.status,

                customers.customer_id,
                customers.full_name AS customer_name,
                customers.email AS customer_email,

                support_agents.agent_id,
                support_agents.full_name AS agent_name,
                support_agents.email AS agent_email,
                support_agents.department AS agent_department

            FROM tickets

            INNER JOIN customers
                ON tickets.customer_id = customers.customer_id

            LEFT JOIN support_agents
                ON tickets.assigned_agent_id = support_agents.agent_id
        """

        if where_clause:
            query += f" WHERE {where_clause}"

        query += " ORDER BY tickets.ticket_id"

        with self._connect() as connection:

            rows = connection.execute(
                query,
                parameters
            ).fetchall()

        return [
            self._row_to_ticket(row)
            for row in rows
        ]

    def get_page(
        self,
        ticket_status=None,
        priority=None,
        keyword=None,
        page=1,
        page_size=10,
        sort_by="ticket_id",
        sort_order="asc",
        customer_id=None,
        assigned_agent_id=None
    ):

        conditions = []
        parameters = []

        if customer_id is not None:
            conditions.append(
                "tickets.customer_id = ?"
            )
            parameters.append(customer_id)

        if assigned_agent_id is not None:
            conditions.append(
                "tickets.assigned_agent_id = ?"
            )
            parameters.append(assigned_agent_id)

        if ticket_status is not None:
            conditions.append(
                "tickets.status = ?"
            )
            parameters.append(ticket_status.value)

        if priority is not None:
            conditions.append(
                "tickets.priority = ?"
            )
            parameters.append(priority.value)

        if keyword is not None:
            escaped_keyword = (
                keyword.lower()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )

            conditions.append(
                """
                (
                    LOWER(tickets.subject) LIKE ? ESCAPE '\\'
                    OR LOWER(tickets.description) LIKE ? ESCAPE '\\'
                    OR LOWER(customers.full_name) LIKE ? ESCAPE '\\'
                )
                """
            )

            search_pattern = f"%{escaped_keyword}%"

            parameters.extend([
                search_pattern,
                search_pattern,
                search_pattern
            ])

        where_clause = ""

        if conditions:
            where_clause = (
                " WHERE " + " AND ".join(conditions)
            )

        sort_columns = {
            "ticket_id": "tickets.ticket_id",
            "priority": """
                CASE tickets.priority
                    WHEN 'Low' THEN 1
                    WHEN 'Medium' THEN 2
                    WHEN 'High' THEN 3
                    WHEN 'Urgent' THEN 4
                END
            """,
            "status": """
                CASE tickets.status
                    WHEN 'Open' THEN 1
                    WHEN 'In Progress' THEN 2
                    WHEN 'Resolved' THEN 3
                    WHEN 'Closed' THEN 4
                END
            """
        }

        sort_column = sort_columns[sort_by]

        direction = (
            "ASC"
            if sort_order == "asc"
            else "DESC"
        )

        with self._connect() as connection:

            count_query = """
                SELECT COUNT(*)
                FROM tickets

                INNER JOIN customers
                    ON tickets.customer_id = customers.customer_id
            """

            count_query += where_clause

            total = connection.execute(
                count_query,
                parameters
            ).fetchone()[0]

            total_pages = (
                (total + page_size - 1) // page_size
            )

            offset = (page - 1) * page_size

            query = """
                SELECT
                    tickets.ticket_id,
                    tickets.subject,
                    tickets.description,
                    tickets.priority,
                    tickets.status,

                    customers.customer_id,
                    customers.full_name AS customer_name,
                    customers.email AS customer_email,

                    support_agents.agent_id,
                    support_agents.full_name AS agent_name,
                    support_agents.email AS agent_email,
                    support_agents.department AS agent_department

                FROM tickets

                INNER JOIN customers
                    ON tickets.customer_id = customers.customer_id

                LEFT JOIN support_agents
                    ON tickets.assigned_agent_id = support_agents.agent_id
            """

            query += where_clause

            query += f"""
                ORDER BY
                    {sort_column} {direction},
                    tickets.ticket_id {direction}

                LIMIT ? OFFSET ?
            """

            query_parameters = [
                *parameters,
                page_size,
                offset
            ]

            rows = connection.execute(
                query,
                query_parameters
            ).fetchall()

        items = [
            self._row_to_ticket(row)
            for row in rows
        ]

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages
        }

    def save(self, tickets):

        if not isinstance(tickets, list):
            raise InvalidObjectTypeError(
                "Tickets must be provided as a list."
            )

        for ticket in tickets:
            self._validate_ticket(ticket)

        with self._connect() as connection:

            for ticket in tickets:
                self._save_related_records(
                    connection,
                    ticket
                )

            connection.execute(
                "DELETE FROM tickets"
            )

            connection.executemany(
                """
            INSERT INTO tickets (
                ticket_id,
                customer_id,
                subject,
                description,
                priority,
                status,
                assigned_agent_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
                [
                    (
                        ticket.ticket_id,
                        *self._ticket_to_database_values(ticket)
                    )
                    for ticket in tickets
                ]
            )

    def load(self):

        return self._fetch_tickets()
