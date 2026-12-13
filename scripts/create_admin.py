
from config.settings import load_settings
from storage.sqlite_user_repository import SQLiteUserRepository
from services.password_service import PasswordService
from models.user import User
from models.enums import UserRole
import sys
import getpass
import sqlite3
from pathlib import Path

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(PROJECT_ROOT))


# Project imports must come after PROJECT_ROOT setup.


def main():

    settings = load_settings()

    database_path = settings["storage"]["file_path"]

    user_repository = SQLiteUserRepository(
        file_path=database_path
    )

    with sqlite3.connect(database_path) as connection:

        user_count = connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

    if user_count > 0:
        raise RuntimeError(
            "Admin bootstrap is only allowed when no users exist."
        )

    print("NovaStore Admin Setup")
    print("---------------------")

    full_name = input("Full name: ").strip()
    email = input("Email: ").strip().lower()

    password = getpass.getpass("Password: ")
    confirm_password = getpass.getpass("Confirm password: ")

    if password != confirm_password:
        raise ValueError("Passwords do not match.")

    if len(password) < 12:
        raise ValueError(
            "Password must contain at least 12 characters."
        )

    password_service = PasswordService()

    password_hash = password_service.hash_password(
        password
    )

    admin = User(
        user_id=1,
        full_name=full_name,
        email=email,
        password_hash=password_hash,
        role=UserRole.ADMIN
    )

    user_repository.add(admin)

    print("\nAdmin account created successfully.")
    print(f"User ID: {admin.user_id}")
    print(f"Email: {admin.email}")
    print(f"Role: {admin.role.value}")


if __name__ == "__main__":
    main()
