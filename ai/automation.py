
"""Event-driven AI work: triage on create + follow-up watcher.

This module runs OUTSIDE request handlers:

- ``auto_triage_ticket`` is queued as a FastAPI background
  task the moment a ticket is created, so a suggestion is
  waiting before anyone opens the ticket.
- ``FollowUpWatcher`` is a periodic loop started at app
  startup that drafts a reply for open tickets with no
  recent activity.

Both are read-only with respect to ticket state: they
produce *suggestions and drafts* that a human applies,
never direct writes to priority, status or replies sent.
"""

import asyncio
import logging
import os
import time

from ai.triage import triage_ticket
from ai.rag import draft_reply


logger = logging.getLogger("novastore")


# --------------------------------------------------
# CONFIGURATION HELPERS
# --------------------------------------------------

def env_flag(name: str, default: bool = True) -> bool:
    """Read a boolean environment variable."""

    raw = os.getenv(name)

    if raw is None:
        return default

    return raw.strip().lower() in (
        "1", "true", "yes", "on"
    )


def env_number(
    name: str,
    default: float,
    minimum: float = 0.0
) -> float:
    """Read a non-negative number from the environment."""

    raw = os.getenv(name)

    if raw is None:
        return default

    try:
        value = float(raw)

    except ValueError:
        logger.warning(
            "Invalid %s=%r; using %s",
            name, raw, default
        )
        return default

    if value < minimum:
        logger.warning(
            "%s=%s below minimum %s; using %s",
            name, value, minimum, default
        )
        return default

    return value


# --------------------------------------------------
# OBSERVABILITY HELPERS
# --------------------------------------------------

def record_run(state, entry: dict):
    """Persist one AI operation; never raises."""

    repository = getattr(state, "ai_run_repository", None)

    if repository is None:
        return

    try:
        repository.record(entry)

    except Exception:
        logger.warning(
            "Failed to record AI run for operation=%s",
            entry.get("operation"),
            exc_info=True
        )


def elapsed_ms(started_at: float) -> int:

    return int((time.perf_counter() - started_at) * 1000)


# --------------------------------------------------
# AUTO-TRIAGE ON TICKET CREATION
# --------------------------------------------------

def auto_triage_ticket(app, ticket_id: int, user_id: int):
    """Background task: triage a freshly created ticket.

    Failures are recorded in the observability log and
    surfaced as ``state: "error"``; they never break the
    ticket creation response.
    """

    state = app.state

    storage = state.storage
    llm_client = getattr(state, "llm_client", None)

    if llm_client is None:
        storage.clear_ai_suggestion(ticket_id)
        return

    # The creator's own quota applies: bulk ticket creation
    # cannot be used to farm model calls.
    limiter = getattr(state, "ai_limiter", None)

    if limiter is not None:

        allowed, _retry_after = limiter.check(
            f"user:{user_id}"
        )

        if not allowed:
            storage.clear_ai_suggestion(ticket_id)
            logger.info(
                "Auto-triage skipped (rate limit): "
                "ticket=%s user=%s",
                ticket_id,
                user_id
            )
            return

    ticket = state.manager.get_ticket(ticket_id)

    if ticket is None:
        storage.clear_ai_suggestion(ticket_id)
        return

    started_at = time.perf_counter()

    try:
        result = triage_ticket(llm_client, ticket)

    except Exception as error:

        storage.set_ai_suggestion_error(ticket_id)

        record_run(state, {
            "operation": "auto_triage",
            "ticket_id": ticket_id,
            "user_id": user_id,
            "model": llm_client.model,
            "success": False,
            "error": str(error)[:500],
            "latency_ms": elapsed_ms(started_at)
        })

        logger.warning(
            "Auto-triage failed for ticket=%s: %s",
            ticket_id,
            error
        )
        return

    storage.save_ai_suggestion(
        ticket_id,
        {
            "priority": result.priority.value,
            "status": result.status.value,
            "department": result.department,
            "reasoning": result.reasoning,
            "confidence": result.confidence
        },
        model=llm_client.model
    )

    record_run(state, {
        "operation": "auto_triage",
        "ticket_id": ticket_id,
        "user_id": user_id,
        "model": llm_client.model,
        "success": True,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "latency_ms": elapsed_ms(started_at)
    })

    logger.info(
        "Auto-triage ready for ticket=%s (%s/%s)",
        ticket_id,
        result.priority.value,
        result.department
    )


# --------------------------------------------------
# SUGGESTED REPLY ON TICKET CREATION
# --------------------------------------------------

def auto_reply_ticket(app, ticket_id: int, user_id: int):
    """Background task: draft a grounded first reply.

    The draft is *stored on the ticket* for a human to
    review, copy and send. Nothing is ever sent to the
    customer from here.
    """

    state = app.state

    storage = state.storage
    llm_client = getattr(state, "llm_client", None)
    rag_index = getattr(state, "rag_index", None)

    if llm_client is None or rag_index is None:
        storage.clear_ai_reply(ticket_id)
        return

    # Same bucket as every other AI call made on behalf
    # of this user: creation cannot farm drafts either.
    limiter = getattr(state, "ai_limiter", None)

    if limiter is not None:

        allowed, _retry_after = limiter.check(
            f"user:{user_id}"
        )

        if not allowed:
            storage.clear_ai_reply(ticket_id)
            logger.info(
                "Auto-reply skipped (rate limit): "
                "ticket=%s user=%s",
                ticket_id,
                user_id
            )
            return

    ticket = state.manager.get_ticket(ticket_id)

    if ticket is None:
        storage.clear_ai_reply(ticket_id)
        return

    started_at = time.perf_counter()

    try:
        draft = draft_reply(llm_client, ticket, rag_index)

    except Exception as error:

        storage.set_ai_reply_error(ticket_id)

        record_run(state, {
            "operation": "auto_reply",
            "ticket_id": ticket_id,
            "user_id": user_id,
            "model": llm_client.model,
            "success": False,
            "error": str(error)[:500],
            "latency_ms": elapsed_ms(started_at)
        })

        logger.warning(
            "Auto-reply failed for ticket=%s: %s",
            ticket_id,
            error
        )
        return

    storage.save_ai_reply(
        ticket_id,
        draft.reply,
        draft.sources,
        model=llm_client.model
    )

    record_run(state, {
        "operation": "auto_reply",
        "ticket_id": ticket_id,
        "user_id": user_id,
        "model": llm_client.model,
        "success": True,
        "input_tokens": draft.input_tokens,
        "output_tokens": draft.output_tokens,
        "latency_ms": elapsed_ms(started_at)
    })

    logger.info(
        "Suggested reply ready for ticket=%s "
        "(%s source(s))",
        ticket_id,
        len(draft.sources)
    )


# --------------------------------------------------
# FOLLOW-UP WATCHER
# --------------------------------------------------

class FollowUpWatcher:
    """Periodically drafts replies for neglected open tickets.

    One draft per ticket, ever: a ticket with any follow-up
    row is skipped on later ticks, so a persistent model
    failure or a chatty interval cannot burn quota.
    """

    def __init__(
        self,
        state,
        interval_seconds: float = 300.0,
        stale_hours: float = 24.0,
        max_per_tick: int = 3
    ):

        if interval_seconds <= 0:
            raise ValueError(
                "interval_seconds must be positive."
            )

        if stale_hours < 0:
            raise ValueError(
                "stale_hours cannot be negative."
            )

        if max_per_tick < 1:
            raise ValueError(
                "max_per_tick must be at least 1."
            )

        self.state = state
        self.interval_seconds = float(interval_seconds)
        self.stale_hours = float(stale_hours)
        self.max_per_tick = int(max_per_tick)

        self.last_scan = None

    def scan_once(self) -> dict:
        """Run one scan; returns counters for logging/tests."""

        stats = {
            "candidates": 0,
            "queued": 0,
            "drafted": 0,
            "errors": 0
        }

        storage = self.state.storage
        llm_client = getattr(self.state, "llm_client", None)
        rag_index = getattr(self.state, "rag_index", None)

        if llm_client is None or rag_index is None:
            return stats

        ticket_ids = storage.get_stale_open_ticket_ids(
            stale_hours=self.stale_hours,
            limit=self.max_per_tick
        )

        stats["candidates"] = len(ticket_ids)

        for ticket_id in ticket_ids:

            # One draft per ticket: skip anything already
            # queued, drafted or failed before.
            if not storage.ensure_follow_up_pending(ticket_id):
                continue

            stats["queued"] += 1

            ticket = self.state.manager.get_ticket(ticket_id)

            if ticket is None:
                continue

            started_at = time.perf_counter()

            try:
                draft = draft_reply(
                    llm_client,
                    ticket,
                    rag_index
                )

            except Exception as error:

                storage.fail_follow_up(ticket_id, error)

                record_run(self.state, {
                    "operation": "follow_up",
                    "ticket_id": ticket_id,
                    "user_id": None,
                    "model": llm_client.model,
                    "success": False,
                    "error": str(error)[:500],
                    "latency_ms": elapsed_ms(started_at)
                })

                stats["errors"] += 1

                logger.warning(
                    "Follow-up draft failed for ticket=%s: %s",
                    ticket_id,
                    error
                )
                continue

            storage.save_follow_up(
                ticket_id,
                draft.reply,
                llm_client.model
            )

            record_run(self.state, {
                "operation": "follow_up",
                "ticket_id": ticket_id,
                "user_id": None,
                "model": llm_client.model,
                "success": True,
                "input_tokens": draft.input_tokens,
                "output_tokens": draft.output_tokens,
                "latency_ms": elapsed_ms(started_at)
            })

            stats["drafted"] += 1

            logger.info(
                "Follow-up draft ready for ticket=%s",
                ticket_id
            )

        self.last_scan = stats

        return stats

    async def run(self):
        """Background loop: wait, scan, repeat."""

        logger.info(
            "Follow-up watcher started "
            "(interval=%ss stale_hours=%s max_per_tick=%s)",
            self.interval_seconds,
            self.stale_hours,
            self.max_per_tick
        )

        while True:

            await asyncio.sleep(self.interval_seconds)

            try:
                await asyncio.to_thread(self.scan_once)

            except Exception:
                logger.exception(
                    "Follow-up watcher tick failed"
                )
