
from models.customer import Customer
from models.support_agent import SupportAgent
from utils.validators import (
    validate_positive_integer,
    validate_non_empty_string,
    validate_email
)
from utils.exceptions import (
    InvalidInputError,
    InvalidObjectTypeError
)


print("TESTING VALIDATORS")


# Testing positive integer
try:
    validate_positive_integer(-5, "Test ID")
except InvalidInputError as error:
    print("Expected Error:", error)


# Testing invalid integer type
try:
    validate_positive_integer("100", "Test ID")
except InvalidObjectTypeError as error:
    print("Expected Error:", error)


# Testing empty string
try:
    validate_non_empty_string("   ", "Test Name")
except InvalidInputError as error:
    print("Expected Error:", error)


# Testing invalid email
try:
    validate_email("invalid-email")
except InvalidInputError as error:
    print("Expected Error:", error)


# Testing boolean as integer
try:
    validate_positive_integer(True, "Test ID")
except InvalidObjectTypeError as error:
    print("Expected Error:", error)


# Testing invalid customer
try:
    Customer(
        customer_id=101,
        full_name="",
        email="ali@example.com"
    )
except InvalidInputError as error:
    print("Expected Error:", error)


# Testing invalid support agent
try:
    SupportAgent(
        agent_id=201,
        full_name="Sara",
        email="invalid-email",
        department="Technical Support"
    )
except InvalidInputError as error:
    print("Expected Error:", error)


print("--------------------")
print("ALL VALIDATION TESTS COMPLETED")
