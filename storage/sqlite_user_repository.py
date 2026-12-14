
import sqlite3

from contextlib import contextmanager
from pathlib import Path

from repositories.user_repository import UserRepository

from models.user import User
from models.enums import UserRole

from utils.exceptions import (
    InvalidObjectTypeError,
    DuplicateUserError,
    UserNotFoundError
)


class SQLiteUserRepository(UserRepository):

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

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS users (

                    user_id INTEGER PRIMARY KEY,

                    full_name TEXT NOT NULL,

                    email TEXT NOT NULL COLLATE NOCASE UNIQUE,

                    password_hash TEXT NOT NULL,

                    role TEXT NOT NULL,

                    is_active INTEGER NOT NULL DEFAULT 1,

                    customer_id INTEGER,

                    agent_id INTEGER,

                    FOREIGN KEY (customer_id)
                        REFERENCES customers(customer_id),

                    FOREIGN KEY (agent_id)
                        REFERENCES support_agents(agent_id),

                    CHECK (
                        role IN (
                            'Admin',
                            'Agent',
                            'Customer'
                        )
                    ),

                    CHECK (
                        is_active IN (0, 1)
                    ),

                    CHECK (
                        (
                            role = 'Admin'
                            AND customer_id IS NULL
                            AND agent_id IS NULL
                        )

                        OR

                        (
                            role = 'Customer'
                            AND customer_id IS NOT NULL
                            AND agent_id IS NULL
                        )

                        OR

                        (
                            role = 'Agent'
                            AND agent_id IS NOT NULL
                            AND customer_id IS NULL
                        )
                    )
                )
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_users_role
                ON users(role)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_users_agent_id
                ON users(agent_id, role)
                """
            )

    def _validate_user(self, user):

        if not isinstance(user, User):
            raise InvalidObjectTypeError(
                "Only User objects can be saved."
            )

    def register_customer(self, full_name, email, password_hash):

        full_name = full_name.strip()
        email = email.strip()

        if len(full_name) < 2:
            raise ValueError("Full name must contain at least 2 characters.")

        try:
            with self._connect() as connection:

                connection.execute("BEGIN IMMEDIATE")

                # Check whether the email already belongs to a user.
                existing_user = connection.execute(
                    """
                    SELECT user_id
                    FROM users
                    WHERE email = ? COLLATE NOCASE
                    """,
                    (email,)
                ).fetchone()

                if existing_user:
                    raise DuplicateUserError(
                        f"Email {email} is already registered."
                    )

                # Reuse an existing customer profile when possible.
                customer_row = connection.execute(
                    """
                    SELECT customer_id
                    FROM customers
                    WHERE email = ? COLLATE NOCASE
                    """,
                    (email,)
                ).fetchone()

                if customer_row:

                    customer_id = customer_row["customer_id"]

                    linked_user = connection.execute(
                        """
                        SELECT user_id
                        FROM users
                        WHERE customer_id = ?
                        AND role = ?
                        """,
                        (customer_id, UserRole.CUSTOMER.value)
                    ).fetchone()

                    if linked_user:
                        raise DuplicateUserError(
                            "This customer already has an account."
                        )

                    connection.execute(
                        """
                        UPDATE customers
                        SET full_name = ?
                        WHERE customer_id = ?
                        """,
                        (full_name, customer_id)
                    )

                else:

                    customer_id = connection.execute(
                        """
                        SELECT COALESCE(MAX(customer_id), 0) + 1
                        FROM customers
                        """
                    ).fetchone()[0]

                    connection.execute(
                        """
                        INSERT INTO customers (
                            customer_id,
                            full_name,
                            email
                        )
                        VALUES (?, ?, ?)
                        """,
                        (customer_id, full_name, email)
                    )

                # Generate a new user ID.
                user_id = connection.execute(
                    """
                    SELECT COALESCE(MAX(user_id), 0) + 1
                    FROM users
                    """
                ).fetchone()[0]

                user = User(
                    user_id=user_id,
                    full_name=full_name,
                    email=email,
                    password_hash=password_hash,
                    role=UserRole.CUSTOMER,
                    customer_id=customer_id
                )

                # Create the customer account.
                connection.execute(
                    """
                    INSERT INTO users (
                        user_id,
                        full_name,
                        email,
                        password_hash,
                        role,
                        is_active,
                        customer_id,
                        agent_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user.user_id,
                        user.full_name,
                        user.email,
                        user.password_hash,
                        user.role.value,
                        int(user.is_active),
                        user.customer_id,
                        None
                    )
                )

        except sqlite3.IntegrityError as error:

            if "email" in str(error).lower():
                raise DuplicateUserError(
                    f"Email {email} is already registered."
                ) from error

            raise

        return user

    def _row_to_user(self, row):

        return User(
            user_id=row["user_id"],
            full_name=row["full_name"],
            email=row["email"],
            password_hash=row["password_hash"],
            role=UserRole(row["role"]),
            is_active=bool(row["is_active"]),
            customer_id=row["customer_id"],
            agent_id=row["agent_id"]
        )

    def add(self, user):

        self._validate_user(user)

        try:
            with self._connect() as connection:

                connection.execute(
                    """
                    INSERT INTO users (
                        user_id,
                        full_name,
                        email,
                        password_hash,
                        role,
                        is_active,
                        customer_id,
                        agent_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user.user_id,
                        user.full_name,
                        user.email,
                        user.password_hash,
                        user.role.value,
                        int(user.is_active),
                        user.customer_id,
                        user.agent_id
                    )
                )

        except sqlite3.IntegrityError as error:

            message = str(error).lower()

            if "users.email" in message:
                raise DuplicateUserError(
                    f"Email {user.email} is already registered."
                ) from error

            if "users.user_id" in message:
                raise DuplicateUserError(
                    f"User with ID {user.user_id} already exists."
                ) from error

            raise

        return user

    def get_by_id(self, user_id):

        with self._connect() as connection:

            row = connection.execute(
                """
                SELECT *
                FROM users
                WHERE user_id = ?
                """,
                (user_id,)
            ).fetchone()

        if row is None:
            return None

        return self._row_to_user(row)

    def get_by_email(self, email):

        with self._connect() as connection:

            row = connection.execute(
                """
                SELECT *
                FROM users
                WHERE email = ?
                """,
                (email,)
            ).fetchone()

        if row is None:
            return None

        return self._row_to_user(row)

    def get_by_agent_id(self, agent_id):

        with self._connect() as connection:

            row = connection.execute(
                """
                SELECT *
                FROM users
                WHERE agent_id = ?
                AND role = ?
                """,
                (
                    agent_id,
                    UserRole.AGENT.value
                )
            ).fetchone()

        if row is None:
            return None

        return self._row_to_user(row)

    def update(self, user):

        self._validate_user(user)

        try:
            with self._connect() as connection:

                cursor = connection.execute(
                    """
                    UPDATE users
                    SET
                        full_name = ?,
                        email = ?,
                        password_hash = ?,
                        role = ?,
                        is_active = ?,
                        customer_id = ?,
                        agent_id = ?
                    WHERE user_id = ?
                    """,
                    (
                        user.full_name,
                        user.email,
                        user.password_hash,
                        user.role.value,
                        int(user.is_active),
                        user.customer_id,
                        user.agent_id,
                        user.user_id
                    )
                )

                if cursor.rowcount == 0:
                    raise UserNotFoundError(
                        f"User with ID {user.user_id} was not found."
                    )

        except sqlite3.IntegrityError as error:

            message = str(error).lower()

            if "users.email" in message:
                raise DuplicateUserError(
                    f"Email {user.email} is already registered."
                ) from error

            raise

        return user

    def delete(self, user_id):

        with self._connect() as connection:

            cursor = connection.execute(
                """
                DELETE FROM users
                WHERE user_id = ?
                """,
                (user_id,)
            )

            if cursor.rowcount == 0:
                raise UserNotFoundError(
                    f"User with ID {user_id} was not found."
                )

        return user_id
