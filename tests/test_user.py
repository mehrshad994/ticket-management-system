
import pytest

from models.user import User
from models.enums import UserRole


def test_create_admin_user():

    user = User(
        user_id=1,
        full_name="Admin User",
        email="admin@novastore.com",
        password_hash="hashed_password",
        role=UserRole.ADMIN
    )

    assert user.user_id == 1
    assert user.role == UserRole.ADMIN
    assert user.is_active is True


def test_create_customer_user():

    user = User(
        user_id=2,
        full_name="Customer User",
        email="customer@novastore.com",
        password_hash="hashed_password",
        role=UserRole.CUSTOMER,
        customer_id=100
    )

    assert user.customer_id == 100
    assert user.agent_id is None


def test_create_agent_user():

    user = User(
        user_id=3,
        full_name="Agent User",
        email="agent@novastore.com",
        password_hash="hashed_password",
        role=UserRole.AGENT,
        agent_id=200
    )

    assert user.agent_id == 200
    assert user.customer_id is None


def test_customer_requires_customer_id():

    with pytest.raises(ValueError):

        User(
            user_id=4,
            full_name="Customer User",
            email="customer2@novastore.com",
            password_hash="hashed_password",
            role=UserRole.CUSTOMER
        )


def test_admin_cannot_have_customer_id():

    with pytest.raises(ValueError):

        User(
            user_id=5,
            full_name="Admin User",
            email="admin2@novastore.com",
            password_hash="hashed_password",
            role=UserRole.ADMIN,
            customer_id=100
        )


def test_deactivate_user():

    user = User(
        user_id=6,
        full_name="Admin User",
        email="admin3@novastore.com",
        password_hash="hashed_password",
        role=UserRole.ADMIN
    )

    user.deactivate()

    assert user.is_active is False


def test_activate_user():

    user = User(
        user_id=7,
        full_name="Admin User",
        email="admin4@novastore.com",
        password_hash="hashed_password",
        role=UserRole.ADMIN,
        is_active=False
    )

    user.activate()

    assert user.is_active is True
