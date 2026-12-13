from datetime import datetime, timedelta, timezone

import jwt

from models.enums import UserRole

from utils.exceptions import (
    AuthenticationError,
    InvalidAccessTokenError
)


class AuthenticationService:

    def __init__(
        self,
        user_repository,
        password_service,
        secret_key: str,
        expires_minutes: int = 30,
        issuer: str = "novastore"
    ):

        if not isinstance(secret_key, str):
            raise TypeError(
                "Secret key must be a string."
            )

        if len(secret_key.encode("utf-8")) < 32:
            raise ValueError(
                "Secret key must contain at least 32 bytes."
            )

        if (
            not isinstance(expires_minutes, int)
            or isinstance(expires_minutes, bool)
            or expires_minutes <= 0
        ):
            raise ValueError(
                "Token expiration must be a positive integer."
            )

        if not isinstance(issuer, str) or not issuer.strip():
            raise ValueError(
                "Issuer must be a non-empty string."
            )

        self.user_repository = user_repository
        self.password_service = password_service

        self.secret_key = secret_key
        self.algorithm = "HS256"

        self.expires_minutes = expires_minutes
        self.issuer = issuer

    def _create_access_token(self, user):

        issued_at = datetime.now(timezone.utc)

        expires_at = issued_at + timedelta(
            minutes=self.expires_minutes
        )

        payload = {
            "sub": str(user.user_id),
            "role": user.role.value,
            "iat": issued_at,
            "exp": expires_at,
            "iss": self.issuer
        }

        return jwt.encode(
            payload,
            self.secret_key,
            algorithm=self.algorithm
        )

    def login(
        self,
        email: str,
        password: str
    ) -> dict:

        if not isinstance(email, str):
            raise TypeError(
                "Email must be a string."
            )

        if not isinstance(password, str):
            raise TypeError(
                "Password must be a string."
            )

        if not email.strip() or not password:
            raise AuthenticationError(
                "Invalid email or password."
            )

        user = self.user_repository.get_by_email(
            email.strip()
        )

        if user is None:
            raise AuthenticationError(
                "Invalid email or password."
            )

        password_is_valid = self.password_service.verify_password(
            password,
            user.password_hash
        )

        if not password_is_valid:
            raise AuthenticationError(
                "Invalid email or password."
            )

        if not user.is_active:
            raise AuthenticationError(
                "Invalid email or password."
            )

        if self.password_service.needs_rehash(
            user.password_hash
        ):

            user.password_hash = self.password_service.hash_password(
                password
            )

            self.user_repository.update(user)

        access_token = self._create_access_token(user)

        return {
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in": self.expires_minutes * 60,
            "user": {
                "user_id": user.user_id,
                "full_name": user.full_name,
                "email": user.email,
                "role": user.role.value
            }
        }

    def decode_access_token(
        self,
        access_token: str
    ) -> dict:

        if not isinstance(access_token, str) or not access_token:
            raise InvalidAccessTokenError(
                "Invalid or expired access token."
            )

        try:

            payload = jwt.decode(
                access_token,
                self.secret_key,
                algorithms=[self.algorithm],
                issuer=self.issuer,
                options={
                    "require": [
                        "sub",
                        "role",
                        "iat",
                        "exp",
                        "iss"
                    ]
                }
            )

            if (
                not isinstance(payload["sub"], str)
                or not payload["sub"].isdigit()
            ):
              raise InvalidAccessTokenError(
        "Invalid or expired access token."
    )

            if (
                not isinstance(payload["role"], str)
                or payload["role"] not in [
                    role.value for role in UserRole
                ]
            ):
                raise InvalidAccessTokenError(
                    "Invalid or expired access token."
                )

            return payload

        except jwt.InvalidTokenError as error:
            raise InvalidAccessTokenError(
                "Invalid or expired access token."
            ) from error
