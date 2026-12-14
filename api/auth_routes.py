from fastapi import APIRouter, Depends
from fastapi import Request, HTTPException
from pydantic import BaseModel, Field
from utils.exceptions import DuplicateUserError
from api.dependencies import (
    get_authentication_service,
    get_current_user
)
from models.user import User
from api.schemas import (
    LoginRequest,
    LoginResponse,
    CurrentUserResponse
)



router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)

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


@router.post("/register", status_code=201)
def register(
    data: RegisterRequest,
    request: Request
):

    password_hash = request.app.state.password_service.hash_password(
        data.password
    )

    try:
        user = request.app.state.user_repository.register_customer(
            full_name=data.full_name,
            email=data.email,
            password_hash=password_hash
        )

    except DuplicateUserError as error:
        raise HTTPException(
            status_code=409,
            detail="Email is already registered."
        ) from error

    return {
        "user_id": user.user_id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role.value
    }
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
