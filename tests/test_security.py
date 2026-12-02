from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from holdledger.config import Settings
from holdledger.infrastructure.security.passwords import PasswordHasher
from holdledger.infrastructure.security.tokens import TokenService


def test_password_hash_verifies_without_storing_plaintext() -> None:
    hasher = PasswordHasher(iterations=1_000)

    first = hasher.hash("A secure local password")
    second = hasher.hash("A secure local password")

    assert first != second
    assert "A secure local password" not in first
    assert hasher.verify("A secure local password", first)
    assert not hasher.verify("wrong password", first)


def test_token_service_round_trips_typed_claims() -> None:
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    service = TokenService(settings)
    now = datetime.now(UTC)
    user_id = uuid4()
    tenant_id = uuid4()
    session_id = uuid4()

    pair = service.issue_pair(
        tenant_id=tenant_id,
        user_id=user_id,
        session_id=session_id,
        membership_version=3,
        access_expires_at=now + timedelta(minutes=10),
        refresh_expires_at=now + timedelta(days=2),
    )

    access = service.decode_access(pair.access_token)
    refresh = service.decode_refresh(pair.refresh_token)
    assert access.user_id == user_id
    assert access.tenant_id == tenant_id
    assert access.session_id == session_id
    assert refresh.membership_version == 3


def test_access_token_rejects_refresh_token_type() -> None:
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    service = TokenService(settings)
    now = datetime.now(UTC)
    pair = service.issue_pair(
        tenant_id=uuid4(),
        user_id=uuid4(),
        session_id=uuid4(),
        membership_version=1,
        access_expires_at=now + timedelta(minutes=10),
        refresh_expires_at=now + timedelta(days=2),
    )

    with pytest.raises(jwt.InvalidTokenError):
        service.decode_access(pair.refresh_token)


def test_tampered_token_is_rejected() -> None:
    settings = Settings(_env_file=None, HOLDLEDGER_ENV="test")
    service = TokenService(settings)
    now = datetime.now(UTC)
    pair = service.issue_pair(
        tenant_id=uuid4(),
        user_id=uuid4(),
        session_id=uuid4(),
        membership_version=1,
        access_expires_at=now + timedelta(minutes=10),
        refresh_expires_at=now + timedelta(days=2),
    )
    header, payload, signature = pair.access_token.split(".")
    tampered = f"{header}.{payload}.{signature[:-1]}x"

    with pytest.raises(jwt.InvalidTokenError):
        service.decode_access(tampered)
