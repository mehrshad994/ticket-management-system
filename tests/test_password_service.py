
import pytest

from services.password_service import PasswordService


@pytest.fixture
def password_service():

    return PasswordService()


def test_hash_password(password_service):

    password = "MySecurePassword123"

    password_hash = password_service.hash_password(
        password
    )

    assert password_hash != password
    assert password_hash.startswith("$argon2id$")


def test_same_password_produces_different_hashes(
    password_service
):

    password = "MySecurePassword123"

    first_hash = password_service.hash_password(
        password
    )

    second_hash = password_service.hash_password(
        password
    )

    assert first_hash != second_hash


def test_verify_correct_password(password_service):

    password = "MySecurePassword123"

    password_hash = password_service.hash_password(
        password
    )

    assert password_service.verify_password(
        password,
        password_hash
    ) is True


def test_verify_incorrect_password(password_service):

    password_hash = password_service.hash_password(
        "MySecurePassword123"
    )

    assert password_service.verify_password(
        "WrongPassword123",
        password_hash
    ) is False


def test_verify_invalid_hash(password_service):

    assert password_service.verify_password(
        "MySecurePassword123",
        "invalid_hash"
    ) is False


def test_hash_empty_password(password_service):

    with pytest.raises(ValueError):

        password_service.hash_password("")


def test_hash_non_string_password(password_service):

    with pytest.raises(TypeError):

        password_service.hash_password(123456)


def test_verify_empty_password(password_service):

    assert password_service.verify_password(
        "",
        "some_hash"
    ) is False


def test_verify_invalid_hash_type(password_service):

    with pytest.raises(TypeError):

        password_service.verify_password(
            "MySecurePassword123",
            123
        )


def test_needs_rehash(password_service):

    password_hash = password_service.hash_password(
        "MySecurePassword123"
    )

    assert password_service.needs_rehash(
        password_hash
    ) is False
