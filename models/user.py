
from models.enums import UserRole
from utils.validators import (
    validate_positive_integer,
    validate_non_empty_string,
    validate_email
)


class User:

    def __init__(
        self,
        user_id: int,
        full_name: str,
        email: str,
        password_hash: str,
        role: UserRole,
        is_active: bool = True,
        customer_id: int | None = None,
        agent_id: int | None = None
    ):

        self.user_id = validate_positive_integer(
            user_id,
            "User ID"
        )

        self.full_name = validate_non_empty_string(
            full_name,
            "User name"
        )

        self.email = validate_email(email)

        self.password_hash = validate_non_empty_string(
            password_hash,
            "Password hash"
        )

        if not isinstance(role, UserRole):
            raise TypeError(
                "Role must be a UserRole."
            )

        if not isinstance(is_active, bool):
            raise TypeError(
                "is_active must be a boolean."
            )

        self.role = role
        self.is_active = is_active

        self.customer_id = customer_id
        self.agent_id = agent_id

        if role == UserRole.CUSTOMER:
            if customer_id is None:
                raise ValueError(
                    "Customer users must have a customer_id."
                )

            if agent_id is not None:
                raise ValueError(
                    "Customer users cannot have an agent_id."
                )

        elif role == UserRole.AGENT:
            if agent_id is None:
                raise ValueError(
                    "Agent users must have an agent_id."
                )

            if customer_id is not None:
                raise ValueError(
                    "Agent users cannot have a customer_id."
                )

        elif role == UserRole.ADMIN:
            if customer_id is not None or agent_id is not None:
                raise ValueError(
                    "Admin users cannot have customer or agent IDs."
                )

    def activate(self):
        self.is_active = True

    def deactivate(self):
        self.is_active = False

    def get_details(self):
        return {
            "user_id": self.user_id,
            "full_name": self.full_name,
            "email": self.email,
            "role": self.role.value,
            "is_active": self.is_active,
            "customer_id": self.customer_id,
            "agent_id": self.agent_id
        }
