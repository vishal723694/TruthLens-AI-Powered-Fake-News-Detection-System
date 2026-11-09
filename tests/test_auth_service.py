import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from truthlens.auth.database import Base
from truthlens.auth.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    RefreshTokenRequest,
    ResetPasswordRequest,
    UserCreate,
    UserLogin,
    UserUpdate,
)
from truthlens.auth.services import AuthService


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_register_user(db_session):
    service = AuthService(db_session)
    user = service.register(
        UserCreate(
            email="test@example.com",
            username="testuser",
            full_name="Test User",
            password="Password123",
        )
    )
    assert user.email == "test@example.com"
    assert user.username == "testuser"


def test_login_success(db_session):
    service = AuthService(db_session)
    service.register(
        UserCreate(
            email="login@example.com",
            username="loginuser",
            full_name="Login User",
            password="Password123",
        )
    )
    token_pair = service.login(UserLogin(email="login@example.com", password="Password123"))
    assert token_pair.access_token
    assert token_pair.refresh_token


def test_login_invalid_password(db_session):
    service = AuthService(db_session)
    service.register(
        UserCreate(
            email="bad@example.com",
            username="baduser",
            full_name="Bad User",
            password="Password123",
        )
    )
    with pytest.raises(HTTPException):
        service.login(UserLogin(email="bad@example.com", password="WrongPassword123"))


def test_refresh_token(db_session):
    service = AuthService(db_session)
    service.register(
        UserCreate(
            email="refresh@example.com",
            username="refreshuser",
            full_name="Refresh User",
            password="Password123",
        )
    )
    token_pair = service.login(UserLogin(email="refresh@example.com", password="Password123"))
    refreshed = service.refresh(RefreshTokenRequest(refresh_token=token_pair.refresh_token))
    assert refreshed.access_token
    assert refreshed.refresh_token


def test_change_password(db_session):
    service = AuthService(db_session)
    service.register(
        UserCreate(
            email="change@example.com",
            username="changeuser",
            full_name="Change User",
            password="Password123",
        )
    )
    service.login(UserLogin(email="change@example.com", password="Password123"))
    user = service.user_repo.get_by_email("change@example.com")
    assert user is not None
    service.change_password(user.id, ChangePasswordRequest(old_password="Password123", new_password="NewPassword123"))
    with pytest.raises(HTTPException):
        service.login(UserLogin(email="change@example.com", password="Password123"))


def test_password_reset_flow(db_session):
    service = AuthService(db_session)
    service.register(
        UserCreate(
            email="reset@example.com",
            username="resetuser",
            full_name="Reset User",
            password="Password123",
        )
    )
    _, token = service.request_password_reset(ForgotPasswordRequest(email="reset@example.com"))
    assert token
    service.reset_password(ResetPasswordRequest(token=token, new_password="ResetPassword456"))
    result = service.login(UserLogin(email="reset@example.com", password="ResetPassword456"))
    assert result.access_token


def test_update_profile(db_session):
    service = AuthService(db_session)
    user = service.register(
        UserCreate(
            email="profile@example.com",
            username="profileuser",
            full_name="Profile User",
            password="Password123",
        )
    )
    updated = service.update_profile(user.id, UserUpdate(username="newprofileuser", full_name="Updated Name"))
    assert updated.username == "newprofileuser"
    assert updated.full_name == "Updated Name"


def test_tokens_issued_in_same_second_are_unique():
    from truthlens.auth.security import create_refresh_token

    assert create_refresh_token("user-1") != create_refresh_token("user-1")


def test_default_secret_rejected_in_production(monkeypatch):
    from truthlens.auth.config import Settings

    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(environment="production", _env_file=None)
    assert Settings(environment="production", jwt_secret_key="x" * 40, _env_file=None)
