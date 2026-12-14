

from pydantic import BaseModel, Field

from models.enums import TicketStatus, TicketPriority


# --------------------------------------------------
# CUSTOMER SCHEMAS
# --------------------------------------------------


class CustomerCreate(BaseModel):

    customer_id: int = Field(gt=0)


class CustomerResponse(BaseModel):

    customer_id: int
    full_name: str
    email: str


# --------------------------------------------------
# SUPPORT AGENT SCHEMAS
# --------------------------------------------------


class SupportAgentAssign(BaseModel):

    agent_id: int = Field(gt=0)


class SupportAgentResponse(BaseModel):

    agent_id: int
    full_name: str
    email: str
    department: str


# --------------------------------------------------
# TICKET CREATE SCHEMA
# --------------------------------------------------


class TicketCreate(BaseModel):

    ticket_id: int = Field(gt=0)
    customer_id: int | None = Field(
        default=None,
        gt=0
    )
    subject: str = Field(
        min_length=1,
        max_length=200
    )
    description: str = Field(
        min_length=1
    )
    priority: TicketPriority = TicketPriority.MEDIUM

# --------------------------------------------------
# TICKET UPDATE SCHEMAS
# --------------------------------------------------

class TicketStatusUpdate(BaseModel):

    status: TicketStatus


class TicketPriorityUpdate(BaseModel):

    priority: TicketPriority


# --------------------------------------------------
# TICKET RESPONSE SCHEMA
# --------------------------------------------------

class AITriageSuggestion(BaseModel):
    """Background AI triage result attached to a ticket."""

    state: str = Field(
        description=(
            "'pending' (being computed), 'ready' "
            "(review and apply) or 'error'."
        )
    )
    priority: TicketPriority | None = None
    status: TicketStatus | None = None
    department: str | None = None
    reasoning: str | None = None
    confidence: float | None = None
    model: str | None = None
    suggested_at: str | None = None


class AIReplyDraft(BaseModel):
    """Background RAG reply draft attached to a ticket.

    Advisory only: a human reviews and sends it. The API
    never delivers it to the customer by itself.
    """

    state: str = Field(
        description=(
            "'pending' (being drafted), 'ready' (review "
            "and send) or 'error'."
        )
    )
    content: str | None = None
    sources: list[str] = Field(default_factory=list)
    model: str | None = None
    drafted_at: str | None = None


class SentReply(BaseModel):
    """The reply a human actually sent to the customer."""

    content: str
    sent_at: str | None = None
    sent_by: int | None = None


class ReplyCreate(BaseModel):
    """Human-approved reply to be delivered to the customer."""

    content: str = Field(
        min_length=1,
        max_length=10000,
        description="Final text sent to the customer."
    )


class CustomerMessageCreate(BaseModel):
    """A customer's reply inside an open ticket thread."""

    content: str = Field(
        min_length=1,
        max_length=10000,
        description="Text the customer adds to the thread."
    )


class TicketMessage(BaseModel):
    """One entry of the ticket conversation.

    The original request (ticket description) is the
    thread's first message but is not stored as a row.
    """

    message_id: int
    sender_role: str = Field(
        description="'customer' or 'staff'."
    )
    content: str
    sent_at: str | None = None


class TicketResponse(BaseModel):

    ticket_id: int
    customer: CustomerResponse
    subject: str
    description: str
    priority: TicketPriority
    status: TicketStatus
    assigned_agent: SupportAgentResponse | None = None
    ai_suggestion: AITriageSuggestion | None = None
    ai_reply: AIReplyDraft | None = None
    reply: SentReply | None = None
    created_at: str | None = None
    messages: list[TicketMessage] = Field(
        default_factory=list,
        description=(
            "Conversation after the original request; "
            "populated on the ticket detail endpoint."
        )
    )


# --------------------------------------------------
# TICKET LIST RESPONSE SCHEMA
# --------------------------------------------------

class TicketBucketCounts(BaseModel):

    new: int
    working: int
    replied: int
    closed: int


class TicketListResponse(BaseModel):

    items: list[TicketResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    buckets: TicketBucketCounts

# --------------------------------------------------
# AUTHENTICATION SCHEMAS
# --------------------------------------------------


class LoginRequest(BaseModel):

    email: str = Field(
        min_length=1,
        max_length=255
    )

    password: str = Field(
        min_length=1,
        max_length=128
    )


class AuthenticatedUserResponse(BaseModel):

    user_id: int
    full_name: str
    email: str
    role: str


class LoginResponse(BaseModel):

    access_token: str
    token_type: str
    expires_in: int
    user: AuthenticatedUserResponse


class CurrentUserResponse(BaseModel):

    user_id: int
    full_name: str
    email: str
    role: str
    is_active: bool


# --------------------------------------------------
# AI SCHEMAS
# --------------------------------------------------


class TriageResponse(BaseModel):

    ticket_id: int
    current_priority: TicketPriority
    suggested_priority: TicketPriority
    current_status: TicketStatus
    suggested_status: TicketStatus
    department: str
    reasoning: str
    confidence: float
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int = 0


class AssistantRequest(BaseModel):

    instruction: str = Field(
        min_length=1,
        max_length=2000
    )


class ToolExecutionResponse(BaseModel):

    name: str
    arguments: dict
    result: str


class AssistantResponse(BaseModel):

    content: str | None
    steps: int
    stopped_reason: str
    tool_executions: list[ToolExecutionResponse]
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int


class RetrievedChunk(BaseModel):

    title: str
    chunk_id: str
    score: float


class DraftReplyResponse(BaseModel):

    ticket_id: int
    reply: str
    sources: list[str]
    retrieved: list[RetrievedChunk]
    model: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int


# --------------------------------------------------
# AI OBSERVABILITY SCHEMAS
# --------------------------------------------------


class AIRunResponse(BaseModel):

    run_id: int
    created_at: str
    operation: str
    ticket_id: int | None
    user_id: int | None
    model: str | None
    success: bool
    error: str | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    steps: int | None
    tool_calls: int | None


class AIRunListResponse(BaseModel):

    items: list[AIRunResponse]
    count: int


class AIRunOperationSummary(BaseModel):

    runs: int
    successes: int | None
    errors: int | None
    input_tokens: int | None
    output_tokens: int | None
    avg_latency_ms: int


class AIRunSummaryResponse(BaseModel):

    total_runs: int
    total_errors: int
    total_input_tokens: int
    total_output_tokens: int
    operations: dict[str, AIRunOperationSummary]


# --------------------------------------------------
# FOLLOW-UP WATCHER SCHEMAS
# --------------------------------------------------

class FollowUpResponse(BaseModel):

    follow_up_id: int
    ticket_id: int
    state: str
    content: str | None
    error: str | None
    model: str | None
    created_at: str
    updated_at: str
    subject: str
    priority: TicketPriority
    status: TicketStatus


class FollowUpListResponse(BaseModel):

    items: list[FollowUpResponse]
    count: int
