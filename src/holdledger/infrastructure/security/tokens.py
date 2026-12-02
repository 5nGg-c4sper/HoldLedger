from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import jwt

from holdledger.config import Settings


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: UUID
    tenant_id: UUID
    session_id: UUID
    membership_version: int


@dataclass(frozen=True, slots=True)
class RefreshClaims:
    user_id: UUID
    tenant_id: UUID
    session_id: UUID
    membership_version: int


@dataclass(frozen=True, slots=True)
class TokenPair:
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime


class TokenService:
    def __init__(self, settings: Settings) -> None:
        self._secret = settings.jwt_secret.get_secret_value()
        self._issuer = settings.jwt_issuer
        self._audience = settings.jwt_audience

    def issue_pair(
        self,
        *,
        tenant_id: UUID,
        user_id: UUID,
        session_id: UUID,
        membership_version: int,
        access_expires_at: datetime,
        refresh_expires_at: datetime,
    ) -> TokenPair:
        issued_at = int(datetime.now(UTC).timestamp())
        common = {
            "sub": str(user_id),
            "tid": str(tenant_id),
            "sid": str(session_id),
            "mrv": membership_version,
            "iss": self._issuer,
            "aud": self._audience,
        }
        access_token = jwt.encode(
            {
                **common,
                "typ": "access",
                "jti": str(uuid4()),
                "iat": issued_at,
                "exp": int(access_expires_at.timestamp()),
            },
            self._secret,
            algorithm="HS256",
        )
        refresh_token = jwt.encode(
            {
                **common,
                "typ": "refresh",
                "jti": str(uuid4()),
                "iat": issued_at,
                "exp": int(refresh_expires_at.timestamp()),
            },
            self._secret,
            algorithm="HS256",
        )
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            access_expires_at=access_expires_at,
            refresh_expires_at=refresh_expires_at,
        )

    def decode_access(self, token: str) -> AccessClaims:
        payload = self._decode(token, expected_type="access")
        return AccessClaims(
            user_id=UUID(payload["sub"]),
            tenant_id=UUID(payload["tid"]),
            session_id=UUID(payload["sid"]),
            membership_version=int(payload["mrv"]),
        )

    def decode_refresh(self, token: str) -> RefreshClaims:
        payload = self._decode(token, expected_type="refresh")
        return RefreshClaims(
            user_id=UUID(payload["sub"]),
            tenant_id=UUID(payload["tid"]),
            session_id=UUID(payload["sid"]),
            membership_version=int(payload["mrv"]),
        )

    def _decode(self, token: str, *, expected_type: str) -> dict:
        payload = jwt.decode(
            token,
            self._secret,
            algorithms=["HS256"],
            audience=self._audience,
            issuer=self._issuer,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "tid", "sid", "mrv", "typ"]},
        )
        if payload["typ"] != expected_type:
            raise jwt.InvalidTokenError("Unexpected token type")
        return payload
