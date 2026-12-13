from datetime import datetime, timedelta, timezone

import jwt
import pytest

from models.user import User
from models.enums import UserRole

from services.password_service import PasswordService
from services.authentication_service import AuthenticationService

from storage.sqlite_storage import SQLiteStorage
from storage.sqlite_user_repository import SQLiteUserRepository

from utils.exceptions import (
    AuthenticationError,
    InvalidAccessTokenError
)


SECRET_KEY = "test-secret-key-that-is-at-least-32-bytes-long"


@pytest.fixture
def auth_setup(tmp_path):

    database_path = tmp_path / "novastore.db"

    SQLiteStorage(
        file_path=database_path
    )

    repository = SQLiteUserRepository(
        file_path=database_path
    )

    password_service = PasswordService()

    raw_password = "SecurePassword123!"

    user = User(
        user_id=1,
        full_name="Test Admin",
        email="admin@novastore.com",
        password_hash=password_service.hash_password(
            raw_password
        ),
        role=UserRole.ADMIN
    )

    repository.add(user)

    authentication_service = AuthenticationService(
        user_repository=repository,
        password_service=password_service,
        secret_key=SECRET_KEY,
        expires_minutes=30
    )

    return {
        "repository": repository,
        "password_service": password_service,
        "authentication_service": authentication_service,
        "user": user,
        "password": raw_password
    }


def test_successful_login(auth_setup):

    service = auth_setup["authentication_service"]

    result = service.login(
        email="admin@novastore.com",
        password=auth_setup["password"]
    )

    assert "access_token" in result
    assert result["token_type"] == "bearer"
    assert result["expires_in"] == 1800

    assert result["user"]["user_id"] == 1
    assert result["user"]["role"] == "Admin"

    assert "password_hash" not in result["user"]


def test_login_with_wrong_password(auth_setup):

    service = auth_setup["authentication_service"]

    with pytest.raises(AuthenticationError):

        service.login(
            email="admin@novastore.com",
            password="WrongPassword123!"
        )


def test_login_with_unknown_email(auth_setup):

    service = auth_setup["authentication_service"]

    with pytest.raises(AuthenticationError):

        service.login(
            email="unknown@novastore.com",
            password="SomePassword123!"
        )


def test_wrong_password_and_unknown_email_use_same_message(
    auth_setup
):

    service = auth_setup["authentication_service"]

    with pytest.raises(AuthenticationError) as wrong_password:

        service.login(
            email="admin@novastore.com",
            password="WrongPassword123!"
        )

    with pytest.raises(AuthenticationError) as unknown_email:

        service.login(
            email="unknown@novastore.com",
            password="SomePassword123!"
        )

    assert str(wrong_password.value) == str(unknown_email.value)


def test_inactive_user_cannot_login(auth_setup):

    repository = auth_setup["repository"]
    service = auth_setup["authentication_service"]
    user = auth_setup["user"]

    user.deactivate()

    repository.update(user)

    with pytest.raises(AuthenticationError):

        service.login(
            email="admin@novastore.com",
            password=auth_setup["password"]
        )


def test_access_token_contains_correct_claims(auth_setup):

    service = auth_setup["authentication_service"]

    result = service.login(
        email="admin@novastore.com",
        password=auth_setup["password"]
    )

    payload = service.decode_access_token(
        result["access_token"]
    )

    assert payload["sub"] == "1"
    assert payload["role"] == "Admin"
    assert payload["iss"] == "novastore"

    assert "iat" in payload
    assert "exp" in payload


def test_invalid_access_token_is_rejected(auth_setup):

    service = auth_setup["authentication_service"]

    with pytest.raises(InvalidAccessTokenError):

        service.decode_access_token(
            "this-is-not-a-valid-token"
        )


def test_expired_access_token_is_rejected(auth_setup):

    service = auth_setup["authentication_service"]

    now = datetime.now(timezone.utc)

    expired_payload = {
        "sub": "1",
        "role": "Admin",
        "iat": now - timedelta(minutes=10),
        "exp": now - timedelta(minutes=5),
        "iss": "novastore"
    }

    expired_token = jwt.encode(
        expired_payload,
        SECRET_KEY,
        algorithm="HS256"
    )

    with pytest.raises(InvalidAccessTokenError):

        service.decode_access_token(
            expired_token
        )


def test_token_signed_with_wrong_secret_is_rejected(auth_setup):

    service = auth_setup["authentication_service"]

    wrong_secret_token = jwt.encode(
        {
            "sub": "1",
            "role": "Admin",
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
            "iss": "novastore"
        },
        "another-secret-key-that-is-at-least-32-bytes-long",
        algorithm="HS256"
    )

    with pytest.raises(InvalidAccessTokenError):

        service.decode_access_token(
            wrong_secret_token
        )


def test_empty_access_token_is_rejected(auth_setup):

    service = auth_setup["authentication_service"]

    with pytest.raises(InvalidAccessTokenError):

        service.decode_access_token("")
