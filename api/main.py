import asyncio
import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from config.settings import load_settings
from utils.logger import setup_logger

from services.ticket_manager import TicketManager
from services.password_service import PasswordService
from services.authentication_service import AuthenticationService

from storage.sqlite_storage import SQLiteStorage
from storage.sqlite_user_repository import SQLiteUserRepository
from storage.sqlite_ai_run_repository import SQLiteAIRunRepository

from ai.client import LLMClient
from ai.rag import build_index
from ai.rate_limit import default_limiter
from ai.automation import (
    FollowUpWatcher,
    env_flag,
    env_number
)

from api.routes import router as ticket_router
from api.auth_routes import router as auth_router
from api.ai_routes import router as ai_router

from utils.exceptions import (
    TicketNotFoundError,
    DuplicateTicketError,
    InvalidInputError,
    InvalidObjectTypeError,
    InvalidTicketOperationError,
    AuthenticationError,
    LLMConfigurationError
)


logger = logging.getLogger("novastore")

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------
# APPLICATION LIFESPAN
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):

    settings = load_settings()

    setup_logger(settings["logging"])

    logger.info("API application starting")

    storage = SQLiteStorage(
        file_path=settings["storage"]["file_path"]
    )

    manager = TicketManager(
        repository=storage
    )

    user_repository = SQLiteUserRepository(
        file_path=settings["storage"]["file_path"]
    )

    password_service = PasswordService()

    authentication_service = AuthenticationService(
        user_repository=user_repository,
        password_service=password_service,
        secret_key=settings["auth"]["secret_key"],
        expires_minutes=settings["auth"][
            "access_token_expire_minutes"
        ],
        issuer=settings["auth"]["issuer"]
    )

    try:
        llm_client = LLMClient.from_environment()

    except LLMConfigurationError as error:
        llm_client = None
        logger.warning(
            "AI features disabled: %s",
            error
        )

    rag_index = build_index(
        PROJECT_ROOT / "knowledge"
    )

    if rag_index is None:
        logger.warning(
            "Knowledge base empty: draft replies disabled."
        )

    ai_run_repository = SQLiteAIRunRepository(
        file_path=settings["storage"]["file_path"]
    )

    app.state.storage = storage
    app.state.manager = manager

    app.state.user_repository = user_repository
    app.state.password_service = password_service
    app.state.authentication_service = authentication_service
    app.state.llm_client = llm_client
    app.state.rag_index = rag_index
    app.state.ai_run_repository = ai_run_repository
    app.state.ai_limiter = default_limiter()

    # Event-driven AI layer: triage new tickets in the
    # background and draft follow-ups for neglected ones.
    app.state.ai_auto_triage = env_flag(
        "AI_AUTO_TRIAGE",
        default=True
    )

    app.state.ai_auto_reply = env_flag(
        "AI_AUTO_REPLY",
        default=True
    )

    watcher = None
    watcher_task = None

    if (
        env_flag("AI_WATCHER_ENABLED", default=True)
        and llm_client is not None
        and rag_index is not None
    ):

        watcher = FollowUpWatcher(
            state=app.state,
            interval_seconds=env_number(
                "AI_WATCHER_INTERVAL_SECONDS",
                300.0,
                minimum=1.0
            ),
            stale_hours=env_number(
                "AI_STALE_HOURS",
                24.0
            ),
            max_per_tick=int(env_number(
                "AI_WATCHER_MAX_PER_TICK",
                3.0,
                minimum=1.0
            ))
        )

        watcher_task = asyncio.create_task(watcher.run())

    app.state.follow_up_watcher = watcher

    logger.info(
        "API started with %s ticket(s)",
        manager.get_ticket_count()
    )

    yield

    if watcher_task is not None:
        watcher_task.cancel()

        try:
            await watcher_task

        except asyncio.CancelledError:
            pass

    if llm_client is not None:
        llm_client.close()

    logger.info("API application stopped")


# --------------------------------------------------
# FASTAPI APPLICATION
# --------------------------------------------------

app = FastAPI(
    title="NovaStore Support API",
    description=(
        "Backend API for managing customer support tickets."
    ),
    version="1.0.0",
    lifespan=lifespan
)
BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static"
)


@app.get("/", include_in_schema=False)
def serve_frontend():
    return FileResponse(STATIC_DIR / "index.html")

# --------------------------------------------------
# ROUTERS
# --------------------------------------------------


app.include_router(auth_router)
app.include_router(ticket_router)
app.include_router(ai_router)


# --------------------------------------------------
# EXCEPTION HANDLERS
# --------------------------------------------------

@app.exception_handler(TicketNotFoundError)
async def ticket_not_found_handler(
    request: Request,
    error: TicketNotFoundError
):

    logger.warning(
        "Ticket not found: %s",
        error
    )

    return JSONResponse(
        status_code=404,
        content={
            "error": "Ticket Not Found",
            "message": str(error)
        }
    )


@app.exception_handler(DuplicateTicketError)
async def duplicate_ticket_handler(
    request: Request,
    error: DuplicateTicketError
):

    logger.warning(
        "Duplicate ticket: %s",
        error
    )

    return JSONResponse(
        status_code=409,
        content={
            "error": "Duplicate Ticket",
            "message": str(error)
        }
    )


@app.exception_handler(InvalidTicketOperationError)
async def invalid_operation_handler(
    request: Request,
    error: InvalidTicketOperationError
):

    logger.warning(
        "Invalid ticket operation: %s",
        error
    )

    return JSONResponse(
        status_code=400,
        content={
            "error": "Invalid Operation",
            "message": str(error)
        }
    )


@app.exception_handler(InvalidInputError)
async def invalid_input_handler(
    request: Request,
    error: InvalidInputError
):

    logger.warning(
        "Invalid input: %s",
        error
    )

    return JSONResponse(
        status_code=400,
        content={
            "error": "Invalid Input",
            "message": str(error)
        }
    )


@app.exception_handler(InvalidObjectTypeError)
async def invalid_object_type_handler(
    request: Request,
    error: InvalidObjectTypeError
):

    logger.warning(
        "Invalid object type: %s",
        error
    )

    return JSONResponse(
        status_code=400,
        content={
            "error": "Invalid Object Type",
            "message": str(error)
        }
    )


@app.exception_handler(AuthenticationError)
async def authentication_error_handler(
    request: Request,
    error: AuthenticationError
):

    logger.warning(
        "Authentication failed"
    )

    return JSONResponse(
        status_code=401,
        content={
            "error": "Authentication Failed",
            "message": str(error)
        },
        headers={
            "WWW-Authenticate": "Bearer"
        }
    )


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.get(
    "/health",
    tags=["System"]
)
def health_check():

    return {
        "status": "healthy",
        "application": "NovaStore Support API"
    }
