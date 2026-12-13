
from utils.validators import (
    validate_positive_integer,
    validate_non_empty_string,
    validate_email
)


class Customer:
    def __init__(
        self,
        customer_id: int,
        full_name: str,
        email: str
    ):

        self.customer_id = validate_positive_integer(
            customer_id,
            "Customer ID"
        )

        self.full_name = validate_non_empty_string(
            full_name,
            "Customer name"
        )

        self.email = validate_email(email)

    def get_details(self):
        return {
            "customer_id": self.customer_id,
            "full_name": self.full_name,
            "email": self.email
        }
