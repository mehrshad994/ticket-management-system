
from storage.json_storage import JSONStorage
from storage.sqlite_storage import SQLiteStorage

from repositories.base import TicketRepository


def test_sqlite_storage_implements_repository(tmp_path):

    storage = SQLiteStorage(
        file_path=tmp_path / "test.db"
    )

    assert isinstance(
        storage,
        TicketRepository
    )


def test_json_storage_implements_repository(tmp_path):

    storage = JSONStorage(
        file_path=tmp_path / "tickets.json"
    )

    assert isinstance(
        storage,
        TicketRepository
    )


def test_repository_methods_exist(tmp_path):

    storage = SQLiteStorage(
        file_path=tmp_path / "test.db"
    )

    assert callable(storage.save)
    assert callable(storage.load)
