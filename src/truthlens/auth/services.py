from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .config import get_settings
from .models import User
from .repositories import PasswordResetTokenRepository, RefreshTokenRepository, UserRepository
from .schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    RefreshTokenRequest,
    ResetPasswordRequest,
    TokenPair,
    UserCreate,
    UserLogin,
    UserResponse,
    UserUpdate,
)
from .security import (
    create_access_token,
    create_password_reset_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


class AuthService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.refresh_repo = RefreshTokenRepository(db)
        self.password_reset_repo = PasswordResetTokenRepository(db)
        self.settings = get_settings()

    def register(self, payload: UserCreate) -> UserResponse:
        if self.user_repo.get_by_email(payload.email):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
        if self.user_repo.get_by_username(payload.username):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already taken")

        user = User(
            email=payload.email,
            username=payload.username,
            full_name=payload.full_name,
            hashed_password=hash_password(payload.password),
        )
        saved = self.user_repo.create(user)
        return UserResponse.model_validate(saved)

    def login(self, payload: UserLogin) -> TokenPair:
        user = self.user_repo.get_by_email(payload.email)
        if not user or not verify_password(payload.password, user.hashed_password):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
        if not user.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive")

        user.last_login = datetime.now(timezone.utc)
        self.user_repo.update(user)

        access_token = create_access_token(user.id)
        refresh_token = create_refresh_token(user.id)
        expires_at = datetime.now(timezone.utc) + timedelta(days=self.settings.refresh_token_expire_days)
        self.refresh_repo.create(user.id, refresh_token, expires_at)

        return TokenPair(access_token=access_token, refresh_token=refresh_token)

    def refresh(self, payload: RefreshTokenRequest) -> TokenPair:
        token_record = self.refresh_repo.get_by_token(payload.refresh_token)
        if not token_record:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
        if token_record.revoked:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked")

        expires_at = token_record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            self.refresh_repo.revoke(token_record)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")

        user = self.user_repo.get_by_id(token_record.user_id)
        if not user or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not active")

        access_token = create_access_token(user.id)
        new_refresh_token = create_refresh_token(user.id)
        self.refresh_repo.revoke(token_record)
        expires_at = datetime.now(timezone.utc) + timedelta(days=self.settings.refresh_token_expire_days)
        self.refresh_repo.create(user.id, new_refresh_token, expires_at)

        return TokenPair(access_token=access_token, refresh_token=new_refresh_token)

    def logout(self, user_id: str, token: str | None = None) -> None:
        if token:
            refresh_token = self.refresh_repo.get_by_token(token)
            if refresh_token:
                self.refresh_repo.revoke(refresh_token)
        if user_id:
            self.refresh_repo.revoke_all_for_user(user_id)

    def get_profile(self, user_id: str) -> UserResponse:
        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        return UserResponse.model_validate(user)

    def update_profile(self, user_id: str, payload: UserUpdate) -> UserResponse:
        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        if payload.username and payload.username != user.username:
            if self.user_repo.get_by_username(payload.username):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already taken")
            user.username = payload.username
        if payload.full_name is not None:
            user.full_name = payload.full_name
        return self.user_repo.update(user)

    def change_password(self, user_id: str, payload: ChangePasswordRequest) -> None:
        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        if not verify_password(payload.old_password, user.hashed_password):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
        user.hashed_password = hash_password(payload.new_password)
        self.user_repo.update(user)

    def request_password_reset(self, payload: ForgotPasswordRequest) -> tuple[str, str]:
        user = self.user_repo.get_by_email(payload.email)
        if not user:
            return "If the email is registered, a reset link has been sent.", ""
        token = create_password_reset_token(user.id)
        expiry = datetime.now(timezone.utc) + timedelta(hours=self.settings.password_reset_token_expire_hours)
        self.password_reset_repo.create(user.id, token, expiry)
        return "If the email is registered, a reset link has been sent.", token

    def reset_password(self, payload: ResetPasswordRequest) -> None:
        decoded = decode_token(payload.token)
        if decoded.get("type") != "password_reset":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid reset token type")
        reset_token = self.password_reset_repo.get_by_token(payload.token)
        if not reset_token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired reset token")

        expires_at = reset_token.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Reset token expired")
        if reset_token.used_at:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Reset token already used")

        user = self.user_repo.get_by_id(decoded["sub"])
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        user.hashed_password = hash_password(payload.new_password)
        self.user_repo.update(user)
        self.password_reset_repo.mark_used(reset_token)

    def get_current_user(self, user_id: str) -> User:
        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        return user
