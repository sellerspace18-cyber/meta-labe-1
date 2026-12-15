"""Authentication, user management, and credential routes."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status

from backend.schemas import (
    AuthUserResponse,
    CreateUserRequest,
    CredentialsUpdateRequest,
    LoginRequest,
    UserListResponse,
    UserResponse,
)
from backend.services.auth import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE,
    create_session_token,
    public_user,
    public_user_record,
    require_admin,
    require_auth,
)
from database.users_repo import (
    create_user,
    get_user_by_id,
    get_user_by_username,
    list_users,
    update_user_credentials,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login", response_model=AuthUserResponse)
def login(request: LoginRequest, response: Response) -> dict[str, Any]:
    user = get_user_by_username(request.username.strip())
    if user is None or not user.get("is_active") or not verify_password(
        request.password,
        user["password_hash"],
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(int(user["id"])),
        max_age=SESSION_MAX_AGE,
        path="/",
        httponly=True,
        samesite="lax",
    )
    return public_user(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout() -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/me", response_model=AuthUserResponse)
def me(user: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    return public_user(user)


@router.get("/users", response_model=UserListResponse)
def users(
    _: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    return {"users": [public_user_record(user) for user in list_users()]}


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def add_user(
    request: CreateUserRequest,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    username = request.username.strip()
    if get_user_by_username(username) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username is already in use.")
    user = create_user(
        username,
        request.password,
        role="USER",
        permissions=["*"],
        created_by=int(admin["id"]),
    )
    return public_user_record(user)


@router.patch("/credentials", response_model=UserResponse)
def update_credentials(
    request: CredentialsUpdateRequest,
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    target_user_id = request.target_user_id or int(current_user["id"])
    if target_user_id != int(current_user["id"]) and current_user.get("role") != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only update your own credentials.",
        )
    target = get_user_by_id(target_user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User was not found.")

    username = request.username.strip() if request.username is not None else None
    if username is not None:
        existing = get_user_by_username(username)
        if existing is not None and int(existing["id"]) != target_user_id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username is already in use.")

    updated = update_user_credentials(
        target_user_id,
        username=username,
        password=request.password,
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User was not found.")
    return public_user_record(updated)
