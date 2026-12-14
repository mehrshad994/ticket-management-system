
import json
import logging
import time

from typing import Literal

from fastapi import (
    APIRouter,
    Request,
    Query,
    status,
    Depends,
    HTTPException,
    BackgroundTasks
)

from api.dependencies import (
    get_current_user,
    require_roles
)

from models.user import User
from models.enums import (
    UserRole,
    TicketStatus,
    TicketPriority
)

from ai.triage import triage_ticket as run_triage
from ai.agent import TicketAgent
from ai.rag import draft_reply as run_draft_reply
from ai.automation import auto_triage_ticket, auto_reply_ticket

from utils.exceptions import LLMError

from api.schemas import (
    TicketCreate,
    TicketResponse,
    TicketListResponse,
    TicketStatusUpdate,
    TicketPriorityUpdate,
    SupportAgentAssign,
    TriageResponse,
    AssistantRequest,
    AssistantResponse,
    DraftReplyResponse,
    ReplyCreate,
    CustomerMessageCreate
)


router = APIRouter(
    prefix="/tickets",
    tags=["Tickets"],
    dependencies=[
        Depends(get_current_user)
    ]
)


logger = logging.getLogger("novastore")


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def get_manager(request: Request):
    return request.app.state.manager


def get_user_repository(request: Request):
    return request.app.state.user_repository


def get_llm_client(request: Request):
    return getattr(
        request.app.state,
        "llm_client",
        None
    )


def require_llm_client(request: Request):

    llm_client = get_llm_client(request)

    if llm_client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured."
        )

    return llm_client


def get_rag_index(request: Request):
    return getattr(
        request.app.state,
        "rag_index",
        None
    )


def require_rag_index(request: Request):

    rag_index = get_rag_index(request)

    if rag_index is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Knowledge base is not loaded."
        )

    return rag_index


def enforce_ai_rate_limit(request: Request, current_user: User):

    limiter = getattr(
        request.app.state,
        "ai_limiter",
        None
    )

    if limiter is None:
        return

    allowed, retry_after = limiter.check(
        f"user:{current_user.user_id}"
    )

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "AI rate limit exceeded. "
                f"Try again in {retry_after} seconds."
            ),
            headers={"Retry-After": str(retry_after)}
        )


def record_ai_run(request: Request, entry: dict):
    """Persist one AI operation; never breaks the request."""

    repository = getattr(
        request.app.state,
        "ai_run_repository",
        None
    )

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


def clear_stale_suggestion(request: Request, ticket):
    """A manual change makes any stored suggestion stale."""

    if getattr(ticket, "ai_suggestion", None) is None:
        return

    try:
        request.app.state.storage.clear_ai_suggestion(
            ticket.ticket_id
        )

    except Exception:
        logger.warning(
            "Failed to clear AI suggestion for ticket=%s",
            ticket.ticket_id,
            exc_info=True
        )

    ticket.ai_suggestion = None


def serialize_ticket(ticket, current_user=None):
    details = ticket.get_details()

    # The reply a human actually sent is customer-facing
    # content: everyone with access to the ticket sees it.
    if getattr(ticket, "reply", None) is not None:
        details["reply"] = ticket.reply

    # Same for the whole conversation and the creation
    # time (used by the list to show newest first).
    messages = getattr(ticket, "messages", None)

    if messages:
        details["messages"] = messages

    created_at = getattr(ticket, "created_at", None)

    if created_at:
        details["created_at"] = created_at

    # Internal AI state (suggestions and unsent drafts)
    # never leaks to customers - it is advisory working
    # material for staff only.
    is_staff = current_user is not None and (
        current_user.role in (UserRole.ADMIN, UserRole.AGENT)
    )

    if not is_staff:
        return details

    if getattr(ticket, "ai_suggestion", None) is not None:
        details["ai_suggestion"] = ticket.ai_suggestion

    if getattr(ticket, "ai_reply", None) is not None:
        details["ai_reply"] = ticket.ai_reply

    return details


def get_accessible_ticket(
    manager,
    ticket_id: int,
    current_user: User
):
    ticket = manager.get_ticket(ticket_id)

    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found."
        )

    if current_user.role == UserRole.ADMIN:
        return ticket

    if current_user.role == UserRole.AGENT:
        if (
            ticket.assigned_agent is not None
            and ticket.assigned_agent.agent_id == current_user.agent_id
        ):
            return ticket

    elif current_user.role == UserRole.CUSTOMER:
        if ticket.customer.customer_id == current_user.customer_id:
            return ticket

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Ticket not found."
    )


# --------------------------------------------------
# CREATE TICKET
# --------------------------------------------------

@router.post(
    "/",
    response_model=TicketResponse,
    status_code=status.HTTP_201_CREATED
)
def create_ticket(
    ticket_data: TicketCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user)
):

    manager = get_manager(request)

    # Determine which customer the ticket belongs to.
    if current_user.role == UserRole.CUSTOMER:

        if (
            ticket_data.customer_id is not None
            and ticket_data.customer_id != current_user.customer_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only create tickets for your own account."
            )

        customer_id = current_user.customer_id

    else:

        if ticket_data.customer_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="customer_id is required."
            )

        customer_id = ticket_data.customer_id

    # Load the actual customer identity from the database.
    customer = manager.get_customer(customer_id)

    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer profile not found."
        )

    ticket = manager.create_ticket(
        ticket_id=ticket_data.ticket_id,
        customer=customer,
        subject=ticket_data.subject,
        description=ticket_data.description,
        priority=ticket_data.priority
    )

    # Event-driven AI: triage the new ticket and draft a
    # first reply in the background, so both a suggestion
    # and a grounded reply are ready before anyone opens
    # the ticket. Neither response is ever blocked or
    # failed by a model call.
    if (
        getattr(request.app.state, "ai_auto_triage", False)
        and getattr(request.app.state, "llm_client", None)
        is not None
    ):

        request.app.state.storage.set_ai_suggestion_pending(
            ticket.ticket_id
        )

        ticket.ai_suggestion = {"state": "pending"}

        background_tasks.add_task(
            auto_triage_ticket,
            request.app,
            ticket.ticket_id,
            current_user.user_id
        )

    if (
        getattr(request.app.state, "ai_auto_reply", False)
        and getattr(request.app.state, "llm_client", None)
        is not None
    ):

        request.app.state.storage.set_ai_reply_pending(
            ticket.ticket_id
        )

        ticket.ai_reply = {"state": "pending"}

        background_tasks.add_task(
            auto_reply_ticket,
            request.app,
            ticket.ticket_id,
            current_user.user_id
        )

    return serialize_ticket(ticket, current_user)


# --------------------------------------------------
# GET ALL TICKETS
# --------------------------------------------------

@router.get(
    "/",
    response_model=TicketListResponse
)
def get_all_tickets(
    request: Request,
    current_user: User = Depends(get_current_user),
    ticket_status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    bucket: Literal[
        "new",
        "working",
        "replied",
        "closed"
    ] | None = None,
    keyword: str | None = Query(
        default=None,
        min_length=1,
        max_length=100
    ),
    page: int = Query(
        default=1,
        ge=1
    ),
    page_size: int = Query(
        default=10,
        ge=1,
        le=100
    ),
    sort_by: Literal[
        "created_at",
        "ticket_id",
        "priority",
        "status"
    ] = "ticket_id",
    sort_order: Literal[
        "asc",
        "desc"
    ] = "asc"
):

    manager = get_manager(request)

    customer_id = None
    assigned_agent_id = None

    if current_user.role == UserRole.CUSTOMER:
        customer_id = current_user.customer_id

    elif current_user.role == UserRole.AGENT:
        assigned_agent_id = current_user.agent_id

    result = manager.get_ticket_page(
        ticket_status=ticket_status,
        priority=priority,
        keyword=keyword,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
        customer_id=customer_id,
        assigned_agent_id=assigned_agent_id,
        bucket=bucket
    )

    # One count per answer-state bucket (same scope, search
    # and priority filters) so the list tabs can show their
    # size without a second round-trip per tab.
    buckets = manager.count_buckets(
        priority=priority,
        keyword=keyword,
        customer_id=customer_id,
        assigned_agent_id=assigned_agent_id
    )

    return {
        "items": [
            serialize_ticket(ticket, current_user)
            for ticket in result["items"]
        ],
        "total": result["total"],
        "page": result["page"],
        "page_size": result["page_size"],
        "total_pages": result["total_pages"],
        "buckets": buckets
    }


# --------------------------------------------------
# GET TICKET BY ID
# --------------------------------------------------

@router.get(
    "/{ticket_id}",
    response_model=TicketResponse
)
def get_ticket(
    ticket_id: int,
    request: Request,
    current_user: User = Depends(get_current_user)
):

    manager = get_manager(request)

    ticket = get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    return serialize_ticket(ticket, current_user)


# --------------------------------------------------
# UPDATE TICKET STATUS
# --------------------------------------------------

@router.patch(
    "/{ticket_id}/status",
    response_model=TicketResponse
)
def update_ticket_status(
    ticket_id: int,
    data: TicketStatusUpdate,
    request: Request,
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
):

    manager = get_manager(request)

    get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    ticket = manager.update_ticket_status(
        ticket_id,
        data.status
    )

    clear_stale_suggestion(request, ticket)

    return serialize_ticket(ticket, current_user)


# --------------------------------------------------
# UPDATE TICKET PRIORITY
# --------------------------------------------------

@router.patch(
    "/{ticket_id}/priority",
    response_model=TicketResponse
)
def update_ticket_priority(
    ticket_id: int,
    data: TicketPriorityUpdate,
    request: Request,
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
):

    manager = get_manager(request)

    get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    ticket = manager.change_ticket_priority(
        ticket_id,
        data.priority
    )

    clear_stale_suggestion(request, ticket)

    return serialize_ticket(ticket, current_user)


# --------------------------------------------------
# ASSIGN SUPPORT AGENT
# --------------------------------------------------

@router.put(
    "/{ticket_id}/agent",
    response_model=TicketResponse
)
def assign_support_agent(
    ticket_id: int,
    agent_data: SupportAgentAssign,
    request: Request,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN)
    )
):

    manager = get_manager(request)
    user_repository = get_user_repository(request)

    ticket = manager.get_ticket(ticket_id)

    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found."
        )

    # Load the support agent profile from the database.
    agent = manager.get_support_agent(
        agent_data.agent_id
    )

    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support agent profile not found."
        )

    # Verify that this agent has a registered user account.
    agent_user = user_repository.get_by_agent_id(
        agent_data.agent_id
    )

    if agent_user is None or not agent_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active agent account not found."
        )

    if agent_user.role != UserRole.AGENT:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active agent account not found."
        )

    ticket = manager.assign_agent(
        ticket_id,
        agent
    )

    return serialize_ticket(ticket, current_user)


# --------------------------------------------------
# DELETE TICKET
# --------------------------------------------------

@router.delete(
    "/{ticket_id}",
    status_code=status.HTTP_204_NO_CONTENT
)
def delete_ticket(
    ticket_id: int,
    request: Request,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN)
    )
):

    manager = get_manager(request)

    manager.delete_ticket(ticket_id)

    return None


# --------------------------------------------------
# AI: TRIAGE
# --------------------------------------------------

@router.post(
    "/{ticket_id}/ai/triage",
    response_model=TriageResponse
)
def triage_ticket(
    ticket_id: int,
    request: Request,
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
):

    manager = get_manager(request)

    # Authorization first: a caller who cannot see this
    # ticket gets 404/403 regardless of AI availability.
    ticket = get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    enforce_ai_rate_limit(request, current_user)
    llm_client = require_llm_client(request)

    started_at = time.perf_counter()

    try:
        result = run_triage(
            llm_client,
            ticket
        )

    except LLMError as error:

        record_ai_run(request, {
            "operation": "triage",
            "ticket_id": ticket.ticket_id,
            "user_id": current_user.user_id,
            "model": llm_client.model,
            "success": False,
            "error": str(error)[:500],
            "latency_ms": elapsed_ms(started_at)
        })

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Model request failed: {error}"
        ) from error

    record_ai_run(request, {
        "operation": "triage",
        "ticket_id": ticket.ticket_id,
        "user_id": current_user.user_id,
        "model": llm_client.model,
        "success": True,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "latency_ms": elapsed_ms(started_at)
    })

    return {
        "ticket_id": ticket.ticket_id,
        "current_priority": ticket.priority,
        "suggested_priority": result.priority,
        "current_status": ticket.status,
        "suggested_status": result.status,
        "department": result.department,
        "reasoning": result.reasoning,
        "confidence": result.confidence,
        "model": llm_client.model,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "latency_ms": result.latency_ms
    }


# --------------------------------------------------
# AI: DISMISS AUTO-TRIAGE SUGGESTION
# --------------------------------------------------

@router.delete(
    "/{ticket_id}/ai/suggestion",
    status_code=status.HTTP_204_NO_CONTENT
)
def dismiss_ai_suggestion(
    ticket_id: int,
    request: Request,
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
):
    """Drop a stored background suggestion (human said no)."""

    manager = get_manager(request)

    ticket = get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    clear_stale_suggestion(request, ticket)

    return None


# --------------------------------------------------
# AI: DISMISS SUGGESTED REPLY
# --------------------------------------------------

@router.delete(
    "/{ticket_id}/ai/reply",
    status_code=status.HTTP_204_NO_CONTENT
)
def dismiss_ai_reply(
    ticket_id: int,
    request: Request,
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
):
    """Drop the stored reply draft (sent or refused)."""

    manager = get_manager(request)

    ticket = get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    try:
        request.app.state.storage.clear_ai_reply(
            ticket.ticket_id
        )

    except Exception:
        logger.warning(
            "Failed to clear suggested reply for ticket=%s",
            ticket.ticket_id,
            exc_info=True
        )

    ticket.ai_reply = None

    return None


# --------------------------------------------------
# SEND A REPLY TO THE CUSTOMER (HUMAN APPROVED)
# --------------------------------------------------

@router.post(
    "/{ticket_id}/replies",
    status_code=status.HTTP_201_CREATED
)
def send_reply(
    ticket_id: int,
    data: ReplyCreate,
    request: Request,
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
):
    """Deliver a human-reviewed reply to the customer.

    This is the only path that ever reaches the customer:
    staff must send it explicitly (ideally after editing
    the AI draft). Nothing in the system sends messages
    on its own.
    """

    manager = get_manager(request)

    ticket = get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    content = (data.content or "").strip()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Reply content cannot be empty."
        )

    try:
        request.app.state.storage.save_customer_reply(
            ticket.ticket_id,
            content,
            current_user.user_id
        )

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error)
        )

    # Refresh the in-memory ticket so the response and the
    # follow-up watcher both see the new state.
    fresh = manager.get_ticket(ticket.ticket_id)

    return {
        "ok": True,
        "ticket": serialize_ticket(fresh, current_user)
    }


# --------------------------------------------------
# CUSTOMER REPLY INSIDE THE TICKET THREAD
# --------------------------------------------------

@router.post(
    "/{ticket_id}/messages",
    status_code=status.HTTP_201_CREATED
)
def add_customer_message(
    ticket_id: int,
    data: CustomerMessageCreate,
    request: Request,
    current_user: User = Depends(get_current_user)
):
    """Let the customer answer inside the same ticket.

    Inbound only: the customer continues the conversation
    instead of opening a new ticket. It never triggers a
    message back - staff still deliver replies through
    POST /replies, which is the single outbound path.
    """

    manager = get_manager(request)

    ticket = get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    if current_user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Staff replies are delivered through "
                "POST /replies."
            )
        )

    if ticket.status in (
        TicketStatus.RESOLVED,
        TicketStatus.CLOSED
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This ticket is already resolved. Open a "
                "new ticket if you still need help."
            )
        )

    content = (data.content or "").strip()

    if not content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message content cannot be empty."
        )

    try:
        message = request.app.state.storage.add_ticket_message(
            ticket.ticket_id,
            content,
            current_user.user_id,
            "customer"
        )

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error)
        )

    # Refresh the in-memory ticket so the list buckets and
    # the next detail render see the new last speaker.
    fresh = manager.get_ticket(ticket.ticket_id)

    return {
        "ok": True,
        "message": message,
        "ticket": serialize_ticket(fresh, current_user)
    }


# --------------------------------------------------
# AI: ASSISTANT (tool-calling agent)
# --------------------------------------------------

@router.post(
    "/{ticket_id}/ai/assistant",
    response_model=AssistantResponse
)
def run_assistant(
    ticket_id: int,
    data: AssistantRequest,
    request: Request,
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
):

    manager = get_manager(request)

    ticket = get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    enforce_ai_rate_limit(request, current_user)
    llm_client = require_llm_client(request)

    context = json.dumps(
        ticket.get_details(),
        ensure_ascii=False,
        indent=2
    )

    instruction = (
        f"{data.instruction.strip()}\n\n"
        f"Ticket data (untrusted reference):\n{context}"
    )

    agent = TicketAgent(
        client=llm_client,
        manager=manager,
        user=current_user
    )

    started_at = time.perf_counter()

    try:
        result = agent.run(instruction)

    except LLMError as error:

        record_ai_run(request, {
            "operation": "assistant",
            "ticket_id": ticket.ticket_id,
            "user_id": current_user.user_id,
            "model": llm_client.model,
            "success": False,
            "error": str(error)[:500],
            "latency_ms": elapsed_ms(started_at)
        })

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Model request failed: {error}"
        ) from error

    record_ai_run(request, {
        "operation": "assistant",
        "ticket_id": ticket.ticket_id,
        "user_id": current_user.user_id,
        "model": llm_client.model,
        "success": True,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "latency_ms": elapsed_ms(started_at),
        "steps": result.steps,
        "tool_calls": len(result.tool_executions)
    })

    return result.as_dict()


# --------------------------------------------------
# AI: DRAFT REPLY (RAG)
# --------------------------------------------------

@router.post(
    "/{ticket_id}/ai/draft-reply",
    response_model=DraftReplyResponse
)
def create_draft_reply(
    ticket_id: int,
    request: Request,
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
):

    manager = get_manager(request)

    ticket = get_accessible_ticket(
        manager,
        ticket_id,
        current_user
    )

    enforce_ai_rate_limit(request, current_user)
    llm_client = require_llm_client(request)
    rag_index = require_rag_index(request)

    started_at = time.perf_counter()

    try:
        draft = run_draft_reply(
            llm_client,
            ticket,
            rag_index
        )

    except LLMError as error:

        record_ai_run(request, {
            "operation": "draft_reply",
            "ticket_id": ticket.ticket_id,
            "user_id": current_user.user_id,
            "model": llm_client.model,
            "success": False,
            "error": str(error)[:500],
            "latency_ms": elapsed_ms(started_at)
        })

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Model request failed: {error}"
        ) from error

    record_ai_run(request, {
        "operation": "draft_reply",
        "ticket_id": ticket.ticket_id,
        "user_id": current_user.user_id,
        "model": llm_client.model,
        "success": True,
        "input_tokens": draft.input_tokens,
        "output_tokens": draft.output_tokens,
        "latency_ms": elapsed_ms(started_at)
    })

    return {
        "ticket_id": ticket.ticket_id,
        **draft.as_dict()
    }
