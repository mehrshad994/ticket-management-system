from fastapi import APIRouter, Depends

from api.dependencies import (
    get_authentication_service,
    get_current_user
)

from api.schemas import (
    LoginRequest,
    LoginResponse,
    CurrentUserResponse
)

from models.user import User


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@router.post(
    "/login",
    response_model=LoginResponse
)
def login(
    credentials: LoginRequest,
    authentication_service=Depends(
        get_authentication_service
    )
):

    return authentication_service.login(
        email=credentials.email,
        password=credentials.password
    )


# --------------------------------------------------
# CURRENT USER
# --------------------------------------------------

@router.get(
    "/me",
    response_model=CurrentUserResponse
)
def get_me(
    current_user: User = Depends(get_current_user)
):

    return {
        "user_id": current_user.user_id,
        "full_name": current_user.full_name,
        "email": current_user.email,
        "role": current_user.role.value,
        "is_active": current_user.is_active
    }
