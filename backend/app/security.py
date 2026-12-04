import hashlib
import hmac

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# 32 MiB per hash, one lane: bounded on a 4 GB host.
password_hasher = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
DUMMY_HASH = password_hasher.hash("timing-only-not-a-user-password")


def verify_password(hashed: str, candidate: str) -> bool:
    try:
        return password_hasher.verify(hashed, candidate)
    except (VerificationError, InvalidHashError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token(token: str) -> str:
    return hmac.new(token.encode(), b"fantasy-os-csrf-v1", hashlib.sha256).hexdigest()
