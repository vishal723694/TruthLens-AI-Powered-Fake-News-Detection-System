from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from src.api.rate_limit import user_rate_limit

from .database import get_db
from .deps import get_auth_service, get_current_user
from .schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    MessageResponse,
    RefreshTokenRequest,
    ResetPasswordRequest,
    TokenPair,
    UserCreate,
    UserLogin,
    UserResponse,
    UserUpdate,
)
from .services import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])

# The token-protected endpoints below are metered per user in three
# groups: "read" (GET /me), "write" (PUT /me, POST /logout) and
# "sensitive" (POST /change-password). Each group has its own sub-limit
# and all three also draw on one per-user global ceiling. The
# unauthenticated endpoints (register, login, refresh, forgot/reset
# password) are deliberately left uncounted.
_rl_read = user_rate_limit("read")
_rl_write = user_rate_limit("write")
_rl_sensitive = user_rate_limit("sensitive")


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: Session = Depends(get_db)) -> UserResponse:
    service = AuthService(db)
    return service.register(payload)


@router.post("/login", response_model=TokenPair)
def login(payload: UserLogin, db: Session = Depends(get_db)) -> TokenPair:
    service = AuthService(db)
    return service.login(payload)


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshTokenRequest, db: Session = Depends(get_db)) -> TokenPair:
    service = AuthService(db)
    return service.refresh(payload)


@router.post("/logout")
def logout(payload: RefreshTokenRequest, current_user=Depends(get_current_user), _rl=Depends(_rl_write), db: Session = Depends(get_db)) -> MessageResponse:
    service = AuthService(db)
    service.logout(user_id=str(current_user.id), token=payload.refresh_token)
    return MessageResponse(message="Successfully logged out")


@router.get("/me", response_model=UserResponse)
def get_me(current_user=Depends(get_current_user), _rl=Depends(_rl_read)) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.put("/me", response_model=UserResponse)
def update_me(payload: UserUpdate, current_user=Depends(get_current_user), _rl=Depends(_rl_write), db: Session = Depends(get_db)) -> UserResponse:
    service = AuthService(db)
    return service.update_profile(str(current_user.id), payload)


@router.post("/change-password")
def change_password(payload: ChangePasswordRequest, current_user=Depends(get_current_user), _rl=Depends(_rl_sensitive), db: Session = Depends(get_db)) -> MessageResponse:
    service = AuthService(db)
    service.change_password(str(current_user.id), payload)
    return MessageResponse(message="Password changed successfully")


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)) -> MessageResponse:
    service = AuthService(db)
    message, token = service.request_password_reset(payload)
    data = {"reset_token": token} if token else None
    return MessageResponse(message=message, data=data)


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)) -> MessageResponse:
    service = AuthService(db)
    service.reset_password(payload)
    return MessageResponse(message="Password reset successful")
