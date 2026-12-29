"""The signing key and admin password are checked before the app starts.

A value printed in this repository is known to everyone, and a short signing
key can be guessed offline from any login token.
"""

from __future__ import annotations

# HS256 keys shorter than the hash output weaken it (RFC 7518 §3.2)
MIN_KEY_BYTES = 32
MIN_ADMIN_PASSWORD = 8

HOW = 'python3 -c "import secrets; print(secrets.token_hex(32))"'

# Examples this repository prints now or printed before
EXAMPLE_KEYS = frozenset(
    {"change-me-in-compose", "3f0c...", "<long random string>", "your_key_here"}
)
EXAMPLE_PASSWORDS = frozenset(
    {
        "admin-dev-password",
        "localdevpassword123",
        "test-admin-pw",
        "<choose one>",
        "admin",
        "password",
        "changeme",
        "change-me",
    }
)


def examples(key: str, admin_password: str) -> list[str]:
    """Values anyone can look up in this repository."""
    found = []
    key, password = key.strip().lower(), admin_password.strip().lower()
    if key in EXAMPLE_KEYS or key.startswith("change"):
        found.append(
            "JWT_SECRET_KEY is an example value that anyone can look up. "
            f"Create one with: {HOW}"
        )
    if password in EXAMPLE_PASSWORDS:
        found.append(
            "ADMIN_PASSWORD is an example value that anyone can look up. Choose "
            "another. If an admin already uses it, also change it in the app: this "
            "setting only creates the first admin."
        )
    return found


def too_short(key: str, admin_password: str) -> list[str]:
    """Values that can be guessed; an empty admin password means no admin."""
    found = []
    if len(key.strip().encode()) < MIN_KEY_BYTES:
        found.append(
            f"JWT_SECRET_KEY needs at least {MIN_KEY_BYTES} bytes. "
            f"Create one with: {HOW}"
        )
    if 0 < len(admin_password.strip()) < MIN_ADMIN_PASSWORD:
        found.append(f"ADMIN_PASSWORD needs at least {MIN_ADMIN_PASSWORD} characters.")
    return found


def problems(key: str, admin_password: str) -> list[str]:
    return examples(key, admin_password) or too_short(key, admin_password)
