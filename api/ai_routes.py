
from fastapi import (
    APIRouter,
    Request,
    Query,
    status,
    Depends,
    HTTPException
)

from api.dependencies import require_roles

from models.user import User
from models.enums import UserRole

from api.schemas import (
    AIRunListResponse,
    AIRunSummaryResponse,
    FollowUpListResponse
)


router = APIRouter(
    prefix="/ai",
    tags=["AI"]
)


def get_run_repository(request: Request):

    repository = getattr(
        request.app.state,
        "ai_run_repository",
        None
    )

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI observability is not configured."
        )

    return repository


@router.get(
    "/runs",
    response_model=AIRunListResponse
)
def list_ai_runs(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    operation: str | None = Query(None),
    ticket_id: int | None = Query(None),
    current_user: User = Depends(
        require_roles(UserRole.ADMIN)
    )
):

    repository = get_run_repository(request)

    try:
        items = repository.list_runs(
            limit=limit,
            operation=operation,
            ticket_id=ticket_id
        )

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error)
        ) from error

    return {
        "items": items,
        "count": len(items)
    }


@router.get(
    "/runs/summary",
    response_model=AIRunSummaryResponse
)
def ai_run_summary(
    request: Request,
    current_user: User = Depends(
        require_roles(UserRole.ADMIN)
    )
):

    repository = get_run_repository(request)

    return repository.summary()


@router.get(
    "/follow-ups",
    response_model=FollowUpListResponse
)
def list_follow_ups(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(
        require_roles(UserRole.ADMIN)
    )
):
    """Drafts produced automatically by the follow-up watcher."""

    storage = getattr(request.app.state, "storage", None)

    if storage is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Storage is not configured."
        )

    try:
        items = storage.list_follow_ups(limit=limit)

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error)
        ) from error

    return {
        "items": items,
        "count": len(items)
    }
