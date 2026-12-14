
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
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


def datetime_now() -> str:
    """UTC timestamp matching SQLite's datetime('now')."""

    return datetime.now(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


# Whose turn is it: the role of the newest message on the
# ticket. A ticket with no message rows yet is just the
# original request, so the customer is the last sender.
# Legacy replies (written before the conversation thread
# existed) fall back to reply_content, which the startup
# backfill also turns into a staff message.
LAST_MESSAGE_ROLE = """
    COALESCE(
        (
            SELECT ticket_messages.sender_role
            FROM ticket_messages
            WHERE ticket_messages.ticket_id
                = tickets.ticket_id
            ORDER BY ticket_messages.message_id DESC
            LIMIT 1
        ),
        CASE
            WHEN tickets.reply_content IS NOT NULL
                THEN 'staff'
            ELSE 'customer'
        END
    )
"""

# Answer-state buckets behind the ticket list tabs. The
# four conditions partition every ticket exactly once:
#   new      -> Open, waiting on the team (last speaker
#               is the customer - includes never answered)
#   working -> picked up by an agent (In Progress)
#   replied -> Open, last message came from the team
#   closed   -> Resolved or Closed
# A customer reply moves an answered ticket back to
# "new": the conversation stays open until it is solved.
TICKET_BUCKETS = {
    "new": (
        "tickets.status = 'Open' "
        f"AND {LAST_MESSAGE_ROLE} = 'customer'"
    ),
    "working": "tickets.status = 'In Progress'",
    "replied": (
        "tickets.status = 'Open' "
        f"AND {LAST_MESSAGE_ROLE} = 'staff'"
    ),
    "closed": "tickets.status IN ('Resolved', 'Closed')"
}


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

            CREATE TABLE IF NOT EXISTS ai_follow_ups (
                follow_up_id INTEGER PRIMARY KEY
                    AUTOINCREMENT,

                ticket_id INTEGER NOT NULL,

                state TEXT NOT NULL DEFAULT 'pending'
                    CHECK (
                        state IN (
                            'pending',
                            'ready',
                            'error'
                        )
                    ),

                content TEXT,

                error TEXT,

                model TEXT,

                created_at TEXT NOT NULL
                    DEFAULT (datetime('now')),

                updated_at TEXT NOT NULL
                    DEFAULT (datetime('now')),

                FOREIGN KEY (ticket_id)
                    REFERENCES tickets(ticket_id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_follow_ups_ticket
            ON ai_follow_ups(ticket_id);

            CREATE TABLE IF NOT EXISTS ticket_messages (
                message_id INTEGER PRIMARY KEY
                    AUTOINCREMENT,

                ticket_id INTEGER NOT NULL,

                sender_user_id INTEGER,

                sender_role TEXT NOT NULL
                    CHECK (
                        sender_role IN ('customer', 'staff')
                    ),

                content TEXT NOT NULL,

                sent_at TEXT NOT NULL
                    DEFAULT (datetime('now')),

                FOREIGN KEY (ticket_id)
                    REFERENCES tickets(ticket_id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS
                idx_ticket_messages_ticket_id
            ON ticket_messages(ticket_id);
            """
            )

            # Migration: columns added after the first release.
            # SQLite fills existing rows with the DEFAULT value.
            existing_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(tickets)"
                )
            }

            additions = {
                "created_at": "TEXT NOT NULL DEFAULT ''",
                "updated_at": "TEXT NOT NULL DEFAULT ''",
                "ai_suggestion_state": (
                    "TEXT CHECK (ai_suggestion_state "
                    "IN ('pending', 'ready', 'error'))"
                ),
                "ai_sug_priority": "TEXT",
                "ai_sug_status": "TEXT",
                "ai_sug_department": "TEXT",
                "ai_sug_reasoning": "TEXT",
                "ai_sug_confidence": "REAL",
                "ai_sug_model": "TEXT",
                "ai_sug_at": "TEXT",
                "ai_reply_state": (
                    "TEXT CHECK (ai_reply_state "
                    "IN ('pending', 'ready', 'error'))"
                ),
                "ai_reply_content": "TEXT",
                "ai_reply_sources": "TEXT",
                "ai_reply_model": "TEXT",
                "ai_reply_at": "TEXT",
                "reply_content": "TEXT",
                "reply_sent_at": "TEXT",
                "reply_sent_by": "INTEGER"
            }

            for column, definition in additions.items():

                if column not in existing_columns:
                    connection.execute(
                        "ALTER TABLE tickets "
                        f"ADD COLUMN {column} {definition}"
                    )

            # Import replies sent before the conversation
            # thread existed, so old tickets show their full
            # history too. Idempotent: it only touches
            # tickets that have no staff message yet.
            connection.execute(
                """
                INSERT INTO ticket_messages (
                    ticket_id,
                    sender_user_id,
                    sender_role,
                    content,
                    sent_at
                )
                SELECT
                    tickets.ticket_id,
                    tickets.reply_sent_by,
                    'staff',
                    tickets.reply_content,
                    COALESCE(
                        tickets.reply_sent_at,
                        tickets.created_at,
                        datetime('now')
                    )
                FROM tickets
                WHERE tickets.reply_content IS NOT NULL
                  AND tickets.reply_content <> ''
                  AND NOT EXISTS (
                      SELECT 1
                      FROM ticket_messages
                      WHERE ticket_messages.ticket_id
                            = tickets.ticket_id
                        AND ticket_messages.sender_role
                            = 'staff'
                  )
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
                        assigned_agent_id,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?,
                            datetime('now'),
                            datetime('now'))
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
                    tickets.created_at,

                    tickets.ai_suggestion_state,
                    tickets.ai_sug_priority,
                    tickets.ai_sug_status,
                    tickets.ai_sug_department,
                    tickets.ai_sug_reasoning,
                    tickets.ai_sug_confidence,
                    tickets.ai_sug_model,
                    tickets.ai_sug_at,

                    tickets.ai_reply_state,
                    tickets.ai_reply_content,
                    tickets.ai_reply_sources,
                    tickets.ai_reply_model,
                    tickets.ai_reply_at,

                    tickets.reply_content,
                    tickets.reply_sent_at,
                    tickets.reply_sent_by,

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

        ticket = self._row_to_ticket(row)

        # The detail view renders the whole conversation;
        # list queries skip this to stay one query per page.
        ticket.messages = self.get_ticket_messages(ticket_id)

        return ticket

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
                        assigned_agent_id = ?,
                        updated_at = datetime('now')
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

        # Empty for rows that predate the column; None
        # tells the UI there is nothing to display.
        ticket.created_at = row["created_at"] or None

        if row["agent_id"] is not None:

            ticket._assigned_agent = SupportAgent(
                agent_id=row["agent_id"],
                full_name=row["agent_name"],
                email=row["agent_email"],
                department=row["agent_department"]
            )

        ticket.ai_suggestion = self._row_to_suggestion(row)
        ticket.ai_reply = self._row_to_reply(row)
        ticket.reply = self._row_to_sent_reply(row)

        return ticket

    def _row_to_suggestion(self, row):
        """Build the stored AI triage suggestion payload."""

        state = row["ai_suggestion_state"]

        if state is None:
            return None

        if state != "ready":
            return {"state": state}

        return {
            "state": "ready",
            "priority": row["ai_sug_priority"],
            "status": row["ai_sug_status"],
            "department": row["ai_sug_department"],
            "reasoning": row["ai_sug_reasoning"],
            "confidence": row["ai_sug_confidence"],
            "model": row["ai_sug_model"],
            "suggested_at": row["ai_sug_at"]
        }

    def _row_to_reply(self, row):
        """Build the stored suggested-reply payload."""

        state = row["ai_reply_state"]

        if state is None:
            return None

        if state != "ready":
            return {"state": state}

        sources = row["ai_reply_sources"]

        if isinstance(sources, str) and sources:

            try:
                sources = json.loads(sources)

            except (TypeError, ValueError):
                sources = [sources]

        else:
            sources = []

        return {
            "state": "ready",
            "content": row["ai_reply_content"],
            "sources": sources,
            "model": row["ai_reply_model"],
            "drafted_at": row["ai_reply_at"]
        }

    def _row_to_sent_reply(self, row):
        """Build the reply a human actually sent."""

        content = row["reply_content"]

        if content is None:
            return None

        return {
            "content": content,
            "sent_at": row["reply_sent_at"],
            "sent_by": row["reply_sent_by"]
        }

    def _fetch_tickets(self, where_clause="", parameters=()):

        query = """
            SELECT
                tickets.ticket_id,
                tickets.subject,
                tickets.description,
                tickets.priority,
                tickets.status,
                tickets.created_at,

                tickets.ai_suggestion_state,
                tickets.ai_sug_priority,
                tickets.ai_sug_status,
                tickets.ai_sug_department,
                tickets.ai_sug_reasoning,
                tickets.ai_sug_confidence,
                tickets.ai_sug_model,
                tickets.ai_sug_at,

                tickets.ai_reply_state,
                tickets.ai_reply_content,
                tickets.ai_reply_sources,
                tickets.ai_reply_model,
                tickets.ai_reply_at,

                tickets.reply_content,
                tickets.reply_sent_at,
                tickets.reply_sent_by,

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

    def _base_conditions(
        self,
        customer_id=None,
        assigned_agent_id=None,
        priority=None,
        keyword=None
    ):
        """Filters shared by pagination and bucket counts."""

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

        return conditions, parameters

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
        assigned_agent_id=None,
        bucket=None
    ):

        conditions, parameters = self._base_conditions(
            customer_id=customer_id,
            assigned_agent_id=assigned_agent_id,
            priority=priority,
            keyword=keyword
        )

        if ticket_status is not None:
            conditions.append(
                "tickets.status = ?"
            )
            parameters.append(ticket_status.value)

        if bucket is not None:
            conditions.append(
                f"({TICKET_BUCKETS[bucket]})"
            )

        where_clause = ""

        if conditions:
            where_clause = (
                " WHERE " + " AND ".join(conditions)
            )

        sort_columns = {
            "ticket_id": "tickets.ticket_id",
            # Newest first when the UI asks for it. Rows
            # created before the column existed keep an
            # empty timestamp and sort after dated rows.
            "created_at": "tickets.created_at",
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
                    tickets.created_at,

                    tickets.ai_suggestion_state,
                    tickets.ai_sug_priority,
                    tickets.ai_sug_status,
                    tickets.ai_sug_department,
                    tickets.ai_sug_reasoning,
                    tickets.ai_sug_confidence,
                    tickets.ai_sug_model,
                    tickets.ai_sug_at,

                    tickets.ai_reply_state,
                    tickets.ai_reply_content,
                    tickets.ai_reply_sources,
                    tickets.ai_reply_model,
                    tickets.ai_reply_at,

                    tickets.reply_content,
                    tickets.reply_sent_at,
                    tickets.reply_sent_by,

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

    def count_buckets(
        self,
        customer_id=None,
        assigned_agent_id=None,
        priority=None,
        keyword=None
    ):
        """Ticket counts for every answer-state bucket.

        Respects the same scope / priority / search filters
        as the list so each tab shows its real size, but
        ignores status and bucket so all four counts come
        back in one query.
        """

        conditions, parameters = self._base_conditions(
            customer_id=customer_id,
            assigned_agent_id=assigned_agent_id,
            priority=priority,
            keyword=keyword
        )

        where_clause = ""

        if conditions:
            where_clause = (
                " WHERE " + " AND ".join(conditions)
            )

        # One CASE per bucket, built from the same single
        # source the list filter uses (TICKET_BUCKETS).
        cases = ", ".join(
            "COALESCE(SUM(CASE WHEN "
            f"{condition} THEN 1 ELSE 0 END), 0)"
            for condition in TICKET_BUCKETS.values()
        )

        query = f"""
            SELECT {cases}
            FROM tickets

            INNER JOIN customers
                ON tickets.customer_id = customers.customer_id
        """

        query += where_clause

        with self._connect() as connection:
            row = connection.execute(
                query,
                parameters
            ).fetchone()

        return dict(zip(TICKET_BUCKETS, row))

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

    # --------------------------------------------------
    # AUTOMATIC AI TRIAGE SUGGESTIONS
    # --------------------------------------------------

    def _set_suggestion_fields(self, connection, ticket_id, values):

        cursor = connection.execute(
            """
            UPDATE tickets
            SET
                ai_suggestion_state = ?,
                ai_sug_priority = ?,
                ai_sug_status = ?,
                ai_sug_department = ?,
                ai_sug_reasoning = ?,
                ai_sug_confidence = ?,
                ai_sug_model = ?,
                ai_sug_at = ?
            WHERE ticket_id = ?
            """,
            (*values, ticket_id)
        )

        return cursor.rowcount

    def set_ai_suggestion_pending(self, ticket_id):
        """Mark a ticket as being triaged in the background."""

        with self._connect() as connection:

            return self._set_suggestion_fields(
                connection,
                ticket_id,
                ("pending", None, None, None, None,
                 None, None, datetime_now())
            )

    def save_ai_suggestion(self, ticket_id, suggestion, model):
        """Persist a completed background triage suggestion."""

        with self._connect() as connection:

            return self._set_suggestion_fields(
                connection,
                ticket_id,
                (
                    "ready",
                    suggestion.get("priority"),
                    suggestion.get("status"),
                    suggestion.get("department"),
                    suggestion.get("reasoning"),
                    suggestion.get("confidence"),
                    model,
                    datetime_now()
                )
            )

    def set_ai_suggestion_error(self, ticket_id):
        """Record that a background triage attempt failed."""

        with self._connect() as connection:

            return self._set_suggestion_fields(
                connection,
                ticket_id,
                ("error", None, None, None, None,
                 None, None, datetime_now())
            )

    def clear_ai_suggestion(self, ticket_id):
        """Drop a suggestion (applied, outdated or refused)."""

        with self._connect() as connection:

            return self._set_suggestion_fields(
                connection,
                ticket_id,
                (None, None, None, None, None,
                 None, None, None)
            )

    # --------------------------------------------------
    # AUTOMATIC SUGGESTED REPLIES
    # --------------------------------------------------

    def _set_reply_fields(self, connection, ticket_id, values):

        cursor = connection.execute(
            """
            UPDATE tickets
            SET
                ai_reply_state = ?,
                ai_reply_content = ?,
                ai_reply_sources = ?,
                ai_reply_model = ?,
                ai_reply_at = ?
            WHERE ticket_id = ?
            """,
            (*values, ticket_id)
        )

        return cursor.rowcount

    def set_ai_reply_pending(self, ticket_id):
        """Mark a ticket as being answered in the background."""

        with self._connect() as connection:

            return self._set_reply_fields(
                connection,
                ticket_id,
                ("pending", None, None, None, datetime_now())
            )

    def save_ai_reply(self, ticket_id, content, sources, model):
        """Persist a completed background reply draft."""

        with self._connect() as connection:

            return self._set_reply_fields(
                connection,
                ticket_id,
                (
                    "ready",
                    content,
                    json.dumps(sources or []),
                    model,
                    datetime_now()
                )
            )

    def set_ai_reply_error(self, ticket_id):
        """Record that a background reply attempt failed."""

        with self._connect() as connection:

            return self._set_reply_fields(
                connection,
                ticket_id,
                ("error", None, None, None, datetime_now())
            )

    def clear_ai_reply(self, ticket_id):
        """Drop the suggested reply (sent or refused)."""

        with self._connect() as connection:

            return self._set_reply_fields(
                connection,
                ticket_id,
                (None, None, None, None, None)
            )

    # --------------------------------------------------
    # REPLIES SENT TO THE CUSTOMER
    # --------------------------------------------------

    def save_customer_reply(
        self,
        ticket_id,
        content,
        user_id
    ):
        """Store the reply a human sent, and consume the draft.

        Sending marks the ticket as active again (so the
        follow-up watcher leaves it alone) and clears the
        AI draft, which has now served its purpose.
        """

        if not isinstance(content, str) or not content.strip():
            raise ValueError("Reply content cannot be empty.")

        with self._connect() as connection:

            cursor = connection.execute(
                """
                UPDATE tickets
                SET
                    reply_content = ?,
                    reply_sent_at = datetime('now'),
                    reply_sent_by = ?,
                    updated_at = datetime('now'),
                    ai_reply_state = NULL,
                    ai_reply_content = NULL,
                    ai_reply_sources = NULL,
                    ai_reply_model = NULL,
                    ai_reply_at = NULL
                WHERE ticket_id = ?
                """,
                (content.strip(), user_id, ticket_id)
            )

            # The thread and the reply columns are written
            # in one transaction so the conversation view
            # and the "last speaker" bucket can never drift
            # apart.
            connection.execute(
                """
                INSERT INTO ticket_messages (
                    ticket_id,
                    sender_user_id,
                    sender_role,
                    content,
                    sent_at
                )
                VALUES (?, ?, 'staff', ?, datetime('now'))
                """,
                (ticket_id, user_id, content.strip())
            )

            return cursor.rowcount

    # --------------------------------------------------
    # CONVERSATION THREAD (customer replies)
    # --------------------------------------------------

    def _row_to_message(self, row):

        return {
            "message_id": row["message_id"],
            "ticket_id": row["ticket_id"],
            "sender_role": row["sender_role"],
            "content": row["content"],
            "sent_at": row["sent_at"]
        }

    def get_ticket_messages(self, ticket_id):
        """Every message on a ticket, oldest first."""

        with self._connect() as connection:

            rows = connection.execute(
                """
                SELECT
                    message_id,
                    ticket_id,
                    sender_role,
                    content,
                    sent_at
                FROM ticket_messages
                WHERE ticket_id = ?
                ORDER BY message_id ASC
                """,
                (ticket_id,)
            ).fetchall()

        return [
            self._row_to_message(row)
            for row in rows
        ]

    def add_ticket_message(
        self,
        ticket_id,
        content,
        user_id,
        sender_role
    ):
        """Append one message to the ticket conversation.

        Customer replies land here; staff replies go
        through save_customer_reply, which writes the same
        table. Touching updated_at keeps the follow-up
        watcher from treating an active conversation as
        neglected.
        """

        if not isinstance(content, str) or not content.strip():
            raise ValueError("Message content cannot be empty.")

        if sender_role not in ("customer", "staff"):
            raise ValueError("Unknown message sender role.")

        with self._connect() as connection:

            cursor = connection.execute(
                """
                INSERT INTO ticket_messages (
                    ticket_id,
                    sender_user_id,
                    sender_role,
                    content,
                    sent_at
                )
                VALUES (?, ?, ?, ?, datetime('now'))
                """,
                (
                    ticket_id,
                    user_id,
                    sender_role,
                    content.strip()
                )
            )

            connection.execute(
                """
                UPDATE tickets
                SET updated_at = datetime('now')
                WHERE ticket_id = ?
                """,
                (ticket_id,)
            )

            row = connection.execute(
                """
                SELECT
                    message_id,
                    ticket_id,
                    sender_role,
                    content,
                    sent_at
                FROM ticket_messages
                WHERE message_id = ?
                """,
                (cursor.lastrowid,)
            ).fetchone()

        return self._row_to_message(row)

    # --------------------------------------------------
    # FOLLOW-UP WATCHER
    # --------------------------------------------------

    def get_stale_open_ticket_ids(self, stale_hours=0, limit=3):
        """Open tickets with no recent activity and no draft yet.

        Tickets are ordered by priority so the most urgent
        customer hears back first. An existing follow-up row
        (in any state) means the ticket is already handled.
        """

        if stale_hours <= 0:
            cutoff = "datetime('now')"
        else:
            cutoff = (
                f"datetime('now', '-{int(stale_hours)} hours')"
            )

        with self._connect() as connection:

            rows = connection.execute(
                f"""
                SELECT tickets.ticket_id
                FROM tickets
                WHERE tickets.status IN ('Open', 'In Progress')
                  AND tickets.updated_at < {cutoff}
                  AND NOT EXISTS (
                      SELECT 1
                      FROM ai_follow_ups
                      WHERE ai_follow_ups.ticket_id
                            = tickets.ticket_id
                  )
                ORDER BY
                    CASE tickets.priority
                        WHEN 'Urgent' THEN 0
                        WHEN 'High' THEN 1
                        WHEN 'Medium' THEN 2
                        ELSE 3
                    END,
                    tickets.updated_at ASC,
                    tickets.ticket_id ASC
                LIMIT ?
                """,
                (int(limit),)
            ).fetchall()

        return [row["ticket_id"] for row in rows]

    def ensure_follow_up_pending(self, ticket_id):
        """Queue a follow-up draft unless one already exists."""

        with self._connect() as connection:

            existing = connection.execute(
                """
                SELECT follow_up_id
                FROM ai_follow_ups
                WHERE ticket_id = ?
                """,
                (ticket_id,)
            ).fetchone()

            if existing is not None:
                return False

            connection.execute(
                """
                INSERT INTO ai_follow_ups (
                    ticket_id,
                    state,
                    updated_at
                )
                VALUES (?, 'pending', datetime('now'))
                """,
                (ticket_id,)
            )

            return True

    def save_follow_up(self, ticket_id, content, model):
        """Store the drafted follow-up reply."""

        with self._connect() as connection:

            connection.execute(
                """
                UPDATE ai_follow_ups
                SET
                    state = 'ready',
                    content = ?,
                    model = ?,
                    error = NULL,
                    updated_at = datetime('now')
                WHERE ticket_id = ?
                """,
                (content, model, ticket_id)
            )

    def fail_follow_up(self, ticket_id, error):
        """Record a failed follow-up draft attempt."""

        with self._connect() as connection:

            connection.execute(
                """
                UPDATE ai_follow_ups
                SET
                    state = 'error',
                    error = ?,
                    updated_at = datetime('now')
                WHERE ticket_id = ?
                """,
                (str(error)[:500], ticket_id)
            )

    def list_follow_ups(self, limit=50):
        """Follow-up drafts joined with their ticket."""

        if not isinstance(limit, int) or limit < 1:
            raise ValueError(
                "limit must be a positive integer."
            )

        with self._connect() as connection:

            rows = connection.execute(
                """
                SELECT
                    ai_follow_ups.follow_up_id,
                    ai_follow_ups.ticket_id,
                    ai_follow_ups.state,
                    ai_follow_ups.content,
                    ai_follow_ups.error,
                    ai_follow_ups.model,
                    ai_follow_ups.created_at,
                    ai_follow_ups.updated_at,

                    tickets.subject,
                    tickets.priority,
                    tickets.status
                FROM ai_follow_ups
                INNER JOIN tickets
                    ON tickets.ticket_id
                       = ai_follow_ups.ticket_id
                ORDER BY ai_follow_ups.follow_up_id DESC
                LIMIT ?
                """,
                (int(limit),)
            ).fetchall()

        return [dict(row) for row in rows]
