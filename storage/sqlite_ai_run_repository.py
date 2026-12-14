
import sqlite3

from contextlib import contextmanager
from pathlib import Path


class SQLiteAIRunRepository:
    """Persistent log of AI operations for observability."""

    def __init__(self, file_path="data/novastore.db"):

        self.file_path = Path(file_path)

        self.file_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self._initialize_database()

    @contextmanager
    def _connect(self):

        connection = sqlite3.connect(
            self.file_path,
            timeout=10
        )

        connection.row_factory = sqlite3.Row

        connection.execute(
            "PRAGMA journal_mode = WAL"
        )

        connection.execute(
            "PRAGMA busy_timeout = 10000"
        )

        try:
            with connection:
                yield connection

        finally:
            connection.close()

    def _initialize_database(self):

        with self._connect() as connection:

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_runs (

                    run_id INTEGER PRIMARY KEY
                        AUTOINCREMENT,

                    created_at TEXT NOT NULL
                        DEFAULT (datetime('now')),

                    operation TEXT NOT NULL,

                    ticket_id INTEGER,

                    user_id INTEGER,

                    model TEXT,

                    success INTEGER NOT NULL,

                    error TEXT,

                    input_tokens INTEGER,

                    output_tokens INTEGER,

                    latency_ms INTEGER NOT NULL DEFAULT 0,

                    steps INTEGER,

                    tool_calls INTEGER
                )
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_ai_runs_op
                ON ai_runs(operation)
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_ai_runs_ticket
                ON ai_runs(ticket_id)
                """
            )

    def record(self, entry: dict) -> int:

        if not isinstance(entry, dict):
            raise ValueError("entry must be a dict.")

        operation = entry.get("operation")

        if not isinstance(operation, str) or not (
            operation.strip()
        ):
            raise ValueError(
                "operation must be a non-empty string."
            )

        if "success" not in entry:
            raise ValueError("success is required.")

        with self._connect() as connection:

            cursor = connection.execute(
                """
                INSERT INTO ai_runs (
                    operation,
                    ticket_id,
                    user_id,
                    model,
                    success,
                    error,
                    input_tokens,
                    output_tokens,
                    latency_ms,
                    steps,
                    tool_calls
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    operation.strip(),
                    entry.get("ticket_id"),
                    entry.get("user_id"),
                    entry.get("model"),
                    1 if entry["success"] else 0,
                    entry.get("error"),
                    entry.get("input_tokens"),
                    entry.get("output_tokens"),
                    int(entry.get("latency_ms") or 0),
                    entry.get("steps"),
                    entry.get("tool_calls")
                )
            )

            return cursor.lastrowid

    def list_runs(
        self,
        limit: int = 50,
        operation: str | None = None,
        ticket_id: int | None = None
    ) -> list:

        if not isinstance(limit, int) or isinstance(
            limit, bool
        ) or limit < 1 or limit > 200:
            raise ValueError(
                "limit must be an integer between 1 and 200."
            )

        sql = "SELECT * FROM ai_runs"
        conditions = []
        parameters = []

        if operation:
            conditions.append("operation = ?")
            parameters.append(operation)

        if ticket_id is not None:
            conditions.append("ticket_id = ?")
            parameters.append(ticket_id)

        if conditions:
            sql += " WHERE " + " AND ".join(conditions)

        sql += " ORDER BY run_id DESC LIMIT ?"

        parameters.append(limit)

        with self._connect() as connection:

            rows = connection.execute(
                sql,
                parameters
            ).fetchall()

        return [dict(row) for row in rows]

    def summary(self) -> dict:
        """Aggregates grouped by operation."""

        with self._connect() as connection:

            rows = connection.execute(
                """
                SELECT
                    operation,
                    COUNT(*) AS runs,
                    SUM(success) AS successes,
                    SUM(CASE WHEN success = 0
                        THEN 1 ELSE 0 END) AS errors,
                    SUM(COALESCE(input_tokens, 0))
                        AS input_tokens,
                    SUM(COALESCE(output_tokens, 0))
                        AS output_tokens,
                    AVG(latency_ms) AS avg_latency_ms
                FROM ai_runs
                GROUP BY operation
                ORDER BY operation
                """
            ).fetchall()

        operations = {}

        for row in rows:

            entry = dict(row)

            entry["avg_latency_ms"] = round(
                entry["avg_latency_ms"] or 0
            )

            operations[entry.pop("operation")] = entry

        return {
            "total_runs": sum(
                entry["runs"] for entry in operations.values()
            ),
            "total_errors": sum(
                entry["errors"] for entry in operations.values()
            ),
            "total_input_tokens": sum(
                entry["input_tokens"]
                for entry in operations.values()
            ),
            "total_output_tokens": sum(
                entry["output_tokens"]
                for entry in operations.values()
            ),
            "operations": operations
        }
