
import sqlite3

import pytest

from models.user import User
from models.enums import UserRole

from storage.sqlite_storage import SQLiteStorage
from storage.sqlite_user_repository import SQLiteUserRepository

from utils.exceptions import (
    InvalidObjectTypeError,
    DuplicateUserError,
    UserNotFoundError
)


@pytest.fixture
def database(tmp_path):

    database_path = tmp_path / "test_users.db"

    # Initialize the existing customer and agent tables.
    SQLiteStorage(file_path=database_path)

    repository = SQLiteUserRepository(
        file_path=database_path
    )

    return repository, database_path


@pytest.fixture
def admin_user():

    return User(
        user_id=1,
        full_name="Admin User",
        email="admin@novastore.com",
        password_hash="hashed_password",
        role=UserRole.ADMIN
    )


def test_add_admin_user(database, admin_user):

    repository, _ = database

    result = repository.add(admin_user)

    assert result.user_id == 1

    saved_user = repository.get_by_id(1)

    assert saved_user is not None
    assert saved_user.email == "admin@novastore.com"
    assert saved_user.role == UserRole.ADMIN


def test_get_user_by_email(database, admin_user):

    repository, _ = database

    repository.add(admin_user)

    user = repository.get_by_email(
        "admin@novastore.com"
    )

    assert user is not None
    assert user.user_id == 1


def test_email_search_is_case_insensitive(
    database,
    admin_user
):

    repository, _ = database

    repository.add(admin_user)

    user = repository.get_by_email(
        "ADMIN@NOVASTORE.COM"
    )

    assert user is not None
    assert user.user_id == 1


def test_get_nonexistent_user(database):

    repository, _ = database

    assert repository.get_by_id(999) is None

    assert repository.get_by_email(
        "missing@novastore.com"
    ) is None


def test_duplicate_user_email(database):

    repository, _ = database

    first_user = User(
        user_id=1,
        full_name="First Admin",
        email="admin@novastore.com",
        password_hash="hash_one",
        role=UserRole.ADMIN
    )

    second_user = User(
        user_id=2,
        full_name="Second Admin",
        email="ADMIN@NOVASTORE.COM",
        password_hash="hash_two",
        role=UserRole.ADMIN
    )

    repository.add(first_user)

    with pytest.raises(DuplicateUserError):
        repository.add(second_user)


def test_update_user(database, admin_user):

    repository, _ = database

    repository.add(admin_user)

    admin_user.full_name = "Updated Admin"

    repository.update(admin_user)

    updated_user = repository.get_by_id(1)

    assert updated_user.full_name == "Updated Admin"


def test_update_nonexistent_user(database):

    repository, _ = database

    user = User(
        user_id=100,
        full_name="Missing User",
        email="missing@novastore.com",
        password_hash="hashed_password",
        role=UserRole.ADMIN
    )

    with pytest.raises(UserNotFoundError):
        repository.update(user)


def test_delete_user(database, admin_user):

    repository, _ = database

    repository.add(admin_user)

    repository.delete(1)

    assert repository.get_by_id(1) is None


def test_delete_nonexistent_user(database):

    repository, _ = database

    with pytest.raises(UserNotFoundError):
        repository.delete(999)


def test_reject_invalid_object(database):

    repository, _ = database

    with pytest.raises(InvalidObjectTypeError):
        repository.add("not a user")


def test_customer_user_requires_existing_customer(
    database
):

    repository, database_path = database

    customer = User(
        user_id=10,
        full_name="Customer User",
        email="customer@novastore.com",
        password_hash="hashed_password",
        role=UserRole.CUSTOMER,
        customer_id=100
    )

    with pytest.raises(sqlite3.IntegrityError):
        repository.add(customer)


def test_customer_user_with_existing_customer(
    database
):

    repository, database_path = database

    # Create the related customer record first.
    with sqlite3.connect(database_path) as connection:

        connection.execute(
            """
            INSERT INTO customers (
                customer_id,
                full_name,
                email
            )
            VALUES (?, ?, ?)
            """,
            (
                100,
                "Customer User",
                "customer@novastore.com"
            )
        )

    customer = User(
        user_id=10,
        full_name="Customer User",
        email="customer@novastore.com",
        password_hash="hashed_password",
        role=UserRole.CUSTOMER,
        customer_id=100
    )

    repository.add(customer)

    saved_user = repository.get_by_id(10)

    assert saved_user.customer_id == 100
    assert saved_user.role == UserRole.CUSTOMER
