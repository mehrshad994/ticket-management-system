
import json
from pathlib import Path

from storage.json_storage import JSONStorage
from storage.sqlite_storage import SQLiteStorage


JSON_FILE = Path("data/tickets.json")
SQLITE_FILE = Path("data/novastore.db")


def migrate():

    if not JSON_FILE.exists():
        print("Source JSON file does not exist.")
        return

    sqlite_storage = SQLiteStorage(
        file_path=SQLITE_FILE
    )

    existing_tickets = sqlite_storage.load()

    if existing_tickets:
        raise RuntimeError(
            "SQLite database already contains tickets. "
            "Migration was stopped to protect existing data."
        )

    with JSON_FILE.open(
        "r",
        encoding="utf-8"
    ) as file:

        data = json.load(file)

    if not isinstance(data, list):
        raise ValueError(
            "JSON storage must contain a list of tickets."
        )

    json_storage = JSONStorage(
        file_path=JSON_FILE
    )

    tickets = []

    for ticket_data in data:

        # Normalize legacy enum value
        if ticket_data.get("status") == "In progress":
            ticket_data["status"] = "In Progress"

        ticket = json_storage._dict_to_ticket(
            ticket_data
        )

        tickets.append(ticket)

    sqlite_storage.save(tickets)

    print(
        f"Migration completed successfully: "
        f"{len(tickets)} ticket(s) migrated."
    )


if __name__ == "__main__":
    migrate()
