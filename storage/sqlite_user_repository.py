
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
            self.file_path
        )

        connection.row_factory = sqlite3.Row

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
