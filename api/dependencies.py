
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from models.user import User
from models.enums import UserRole

from utils.exceptions import InvalidAccessTokenError


bearer_scheme = HTTPBearer(
    auto_error=False
)


def get_authentication_service(request: Request):

    return request.app.state.authentication_service


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    )
) -> User:

    if credentials is None:

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        )

    authentication_service = get_authentication_service(
        request
    )

    try:

        payload = authentication_service.decode_access_token(
            credentials.credentials
        )

    except InvalidAccessTokenError:

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        )

    user_id = int(payload["sub"])

    user_repository = request.app.state.user_repository

    user = user_repository.get_by_id(user_id)

    if user is None or not user.is_active:

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is unavailable.",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        )

    return user


def require_roles(*allowed_roles: UserRole):

    if not allowed_roles:
        raise ValueError(
            "At least one role must be specified."
        )

    if not all(
        isinstance(role, UserRole)
        for role in allowed_roles
    ):
        raise TypeError(
            "All allowed roles must be UserRole values."
        )

    def role_checker(
        current_user: User = Depends(get_current_user)
    ) -> User:

        if current_user.role not in allowed_roles:

            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action."
            )

        return current_user

    return role_checker


def get_admin_user(
    current_user: User = Depends(
        require_roles(UserRole.ADMIN)
    )
) -> User:

    return current_user


def get_staff_user(
    current_user: User = Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.AGENT
        )
    )
) -> User:

    return current_user
