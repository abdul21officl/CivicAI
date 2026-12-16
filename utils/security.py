"""
security.py
-----------
Password hashing (SHA-256 with per-app salt) and simple role-based
access helpers. For a production system a stronger KDF (bcrypt/argon2)
would be used, but hashlib keeps this project dependency-free while
still never storing plaintext passwords, satisfying the
"Encrypted Password" requirement.
"""

import hashlib
import hmac
import os

# A static pepper adds a second secret layer on top of the hash.
# In a real deployment this would come from an environment variable.
_PEPPER = "CivicAI_Secure_Pepper_2026"


def hash_password(plain_password: str) -> str:
    """Return a salted SHA-256 hash in the form salt$hash (hex)."""
    salt = os.urandom(16).hex()
    digest = hashlib.sha256((salt + plain_password + _PEPPER).encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Recompute the hash with the stored salt and compare safely."""
    try:
        salt, digest = stored_hash.split("$")
    except ValueError:
        return False
    expected = hashlib.sha256((salt + plain_password + _PEPPER).encode("utf-8")).hexdigest()
    return hmac.compare_digest(expected, digest)


class RoleGuard:
    """Small helper for role based access checks used across dashboards."""

    def __init__(self, current_role: str):
        self.current_role = current_role

    def allow(self, *allowed_roles) -> bool:
        return self.current_role in allowed_roles
