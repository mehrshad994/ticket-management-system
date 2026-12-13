
from utils.validators import (
    validate_positive_integer,
    validate_non_empty_string,
    validate_email
)


class SupportAgent:
    def __init__(
        self,
        agent_id: int,
        full_name: str,
        email: str,
        department: str
    ):

        self.agent_id = validate_positive_integer(
            agent_id,
            "Agent ID"
        )

        self.full_name = validate_non_empty_string(
            full_name,
            "Agent name"
        )

        self.email = validate_email(email)

        self.department = validate_non_empty_string(
            department,
            "Department"
        )

    def get_details(self):
        return {
            "agent_id": self.agent_id,
            "full_name": self.full_name,
            "email": self.email,
            "department": self.department
        }
