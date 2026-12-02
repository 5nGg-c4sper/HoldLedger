import base64
import hashlib
import hmac
import secrets


class PasswordHasher:
    """PBKDF2-HMAC-SHA256 password hashing with versioned parameters."""

    algorithm = "pbkdf2_sha256"

    def __init__(self, *, iterations: int = 600_000) -> None:
        self._iterations = iterations

    def hash(self, password: str) -> str:
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            self._iterations,
            dklen=32,
        )
        return (
            f"${self.algorithm}${self._iterations}"
            f"${base64.urlsafe_b64encode(salt).decode()}"
            f"${base64.urlsafe_b64encode(digest).decode()}"
        )

    def verify(self, password: str, password_hash: str) -> bool:
        try:
            algorithm, iterations, salt, expected = password_hash.split("$")[1:]
            if algorithm != self.algorithm:
                return False
            salt_bytes = base64.urlsafe_b64decode(salt.encode())
            expected_bytes = base64.urlsafe_b64decode(expected.encode())
            actual = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                salt_bytes,
                int(iterations),
                dklen=len(expected_bytes),
            )
            return hmac.compare_digest(actual, expected_bytes)
        except (ValueError, TypeError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        try:
            algorithm, iterations, _, _ = password_hash.split("$")[1:]
            return algorithm != self.algorithm or int(iterations) != self._iterations
        except (ValueError, TypeError):
            return True
