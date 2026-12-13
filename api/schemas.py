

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

class TicketResponse(BaseModel):

    ticket_id: int
    customer: CustomerResponse
    subject: str
    description: str
    priority: TicketPriority
    status: TicketStatus
    assigned_agent: SupportAgentResponse | None = None


# --------------------------------------------------
# TICKET LIST RESPONSE SCHEMA
# --------------------------------------------------

class TicketListResponse(BaseModel):

    items: list[TicketResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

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
