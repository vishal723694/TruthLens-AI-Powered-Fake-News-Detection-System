from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PasswordResetToken, RefreshToken, User
from .security import hash_token


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: str) -> User | None:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        return self.db.execute(select(User).where(User.email == email)).scalar_one_or_none()

    def get_by_username(self, username: str) -> User | None:
        return self.db.execute(select(User).where(User.username == username)).scalar_one_or_none()

    def create(self, user: User) -> User:
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def update(self, user: User) -> User:
        self.db.commit()
        self.db.refresh(user)
        return user

    def delete(self, user: User) -> None:
        self.db.delete(user)
        self.db.commit()


class RefreshTokenRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, user_id: str, token: str, expires_at: datetime) -> RefreshToken:
        refresh_token = RefreshToken(
            user_id=user_id,
            token_hash=hash_token(token),
            expires_at=expires_at,
        )
        self.db.add(refresh_token)
        self.db.commit()
        self.db.refresh(refresh_token)
        return refresh_token

    def get_by_token(self, token: str) -> RefreshToken | None:
        return self.db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(token))
        ).scalar_one_or_none()

    def revoke_all_for_user(self, user_id: str) -> None:
        tokens = self.db.execute(select(RefreshToken).where(RefreshToken.user_id == user_id)).scalars().all()
        for token in tokens:
            token.revoked = True
        self.db.commit()

    def revoke(self, token: RefreshToken) -> None:
        token.revoked = True
        self.db.commit()


class PasswordResetTokenRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, user_id: str, token: str, expires_at: datetime) -> PasswordResetToken:
        reset_token = PasswordResetToken(
            user_id=user_id,
            token_hash=hash_token(token),
            expires_at=expires_at,
        )
        self.db.add(reset_token)
        self.db.commit()
        self.db.refresh(reset_token)
        return reset_token

    def get_by_token(self, token: str) -> PasswordResetToken | None:
        return self.db.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token))
        ).scalar_one_or_none()

    def get_by_user(self, user_id: str) -> PasswordResetToken | None:
        return (
            self.db.execute(
                select(PasswordResetToken)
                .where(PasswordResetToken.user_id == user_id)
                .order_by(PasswordResetToken.created_at.desc())
            )
            .scalars()
            .first()
        )

    def mark_used(self, token: PasswordResetToken) -> None:
        token.used_at = datetime.now(timezone.utc)
        self.db.commit()

    def invalidate_for_user(self, user_id: str) -> None:
        tokens = (
            self.db.execute(select(PasswordResetToken).where(PasswordResetToken.user_id == user_id)).scalars().all()
        )
        for token in tokens:
            token.used_at = datetime.now(timezone.utc)
        self.db.commit()
