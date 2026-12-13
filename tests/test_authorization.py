
import pytest

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api.dependencies import require_roles
from models.enums import UserRole
from models.user import User


def create_user(role):

    customer_id = (
        1 if role == UserRole.CUSTOMER else None
    )

    agent_id = (
        1 if role == UserRole.AGENT else None
    )

    return User(
        user_id=1,
        full_name="Test User",
        email="test@example.com",
        password_hash="test-hash",
        role=role,
        customer_id=customer_id,
        agent_id=agent_id
    )


@pytest.fixture
def app():

    application = FastAPI()

    @application.get("/admin")
    def admin_endpoint(
        user: User = Depends(
            require_roles(UserRole.ADMIN)
        )
    ):
        return {
            "message": "Admin access granted",
            "role": user.role.value
        }

    @application.get("/staff")
    def staff_endpoint(
        user: User = Depends(
            require_roles(
                UserRole.ADMIN,
                UserRole.AGENT
            )
        )
    ):
        return {
            "message": "Staff access granted",
            "role": user.role.value
        }

    return application


@pytest.fixture
def client(app):

    return TestClient(app)


def authenticate(client, role):

    user = create_user(role)

    app = client.app

    app.dependency_overrides[
        __import__(
            "api.dependencies",
            fromlist=["get_current_user"]
        ).get_current_user
    ] = lambda: user

    return user


def test_admin_can_access_admin_endpoint(client):

    authenticate(client, UserRole.ADMIN)

    response = client.get("/admin")

    assert response.status_code == 200
    assert response.json()["role"] == "Admin"


def test_agent_cannot_access_admin_endpoint(client):

    authenticate(client, UserRole.AGENT)

    response = client.get("/admin")

    assert response.status_code == 403


def test_customer_cannot_access_admin_endpoint(client):

    authenticate(client, UserRole.CUSTOMER)

    response = client.get("/admin")

    assert response.status_code == 403


def test_admin_can_access_staff_endpoint(client):

    authenticate(client, UserRole.ADMIN)

    response = client.get("/staff")

    assert response.status_code == 200


def test_agent_can_access_staff_endpoint(client):

    authenticate(client, UserRole.AGENT)

    response = client.get("/staff")

    assert response.status_code == 200


def test_customer_cannot_access_staff_endpoint(client):

    authenticate(client, UserRole.CUSTOMER)

    response = client.get("/staff")

    assert response.status_code == 403


def test_require_roles_rejects_empty_roles():

    with pytest.raises(ValueError):

        require_roles()


def test_require_roles_rejects_invalid_role():

    with pytest.raises(TypeError):

        require_roles("Admin")
