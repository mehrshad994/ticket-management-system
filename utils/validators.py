
from utils.exceptions import InvalidInputError, InvalidObjectTypeError


def validate_positive_integer(value, field_name="ID"):

    if not isinstance(value, int) or isinstance(value, bool):
        raise InvalidObjectTypeError(
            f"{field_name} must be an integer."
        )

    if value <= 0:
        raise InvalidInputError(
            f"{field_name} must be greater than zero."
        )

    return value


def validate_non_empty_string(value, field_name):

    if not isinstance(value, str):
        raise InvalidObjectTypeError(
            f"{field_name} must be a string."
        )

    value = value.strip()

    if not value:
        raise InvalidInputError(
            f"{field_name} cannot be empty."
        )

    return value


def validate_email(email):

    email = validate_non_empty_string(email, "Email")

    if "@" not in email:
        raise InvalidInputError("Invalid email address.")

    local_part, domain = email.rsplit("@", 1)

    if not local_part or "." not in domain:
        raise InvalidInputError("Invalid email address.")

    if domain.startswith(".") or domain.endswith("."):
        raise InvalidInputError("Invalid email address.")

    return email.lower()
