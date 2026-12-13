
from argon2 import PasswordHasher
from argon2.exceptions import (
    VerifyMismatchError,
    VerificationError,
    InvalidHashError
)


class PasswordService:

    def __init__(self):

        self._hasher = PasswordHasher()

    def hash_password(self, password: str) -> str:

        if not isinstance(password, str):
            raise TypeError(
                "Password must be a string."
            )

        if not password:
            raise ValueError(
                "Password cannot be empty."
            )

        return self._hasher.hash(password)

    def verify_password(
        self,
        password: str,
        password_hash: str
    ) -> bool:

        if not isinstance(password, str):
            raise TypeError(
                "Password must be a string."
            )

        if not isinstance(password_hash, str):
            raise TypeError(
                "Password hash must be a string."
            )

        if not password or not password_hash:
            return False

        try:
            return self._hasher.verify(
                password_hash,
                password
            )

        except VerifyMismatchError:
            return False

        except (VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:

        if not isinstance(password_hash, str):
            raise TypeError(
                "Password hash must be a string."
            )

        if not password_hash:
            raise ValueError(
                "Password hash cannot be empty."
            )

        try:
            return self._hasher.check_needs_rehash(
                password_hash
            )

        except (VerificationError, InvalidHashError):
            return True
