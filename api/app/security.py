"""Authentication primitives and the role-based access control (RBAC) matrix.

bcrypt password hashes plus opaque, revocable bearer tokens (only a SHA-256 digest is stored).
Enterprise SSO (OIDC / Microsoft Entra ID) is on the roadmap.
"""

import hashlib
import secrets
from enum import StrEnum

import bcrypt

from app.config import get_settings

TOKEN_PREFIX = "bg_"  # noqa: S105 - public prefix so leaked tokens are easy for secret scanners to detect


class Permission(StrEnum):
    VIEW_SUMMARY = "summary:view"  # posture headline, narratives, trends
    VIEW_EVIDENCE = "evidence:view"  # underlying registers: risks, controls, findings, incidents, vendors
    VIEW_REPORTS = "reports:view"  # report history, preview and download
    GENERATE_REPORTS = "reports:generate"
    ASK_ASSISTANT = "assistant:ask"
    VIEW_AUDIT_LOG = "audit_log:view"
    MANAGE_USERS = "users:manage"


ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "admin": frozenset(Permission),
    "security_lead": frozenset(Permission) - {Permission.MANAGE_USERS},
    "analyst": frozenset(
        {Permission.VIEW_SUMMARY, Permission.VIEW_EVIDENCE, Permission.VIEW_REPORTS, Permission.ASK_ASSISTANT}
    ),
    "executive": frozenset(
        {
            Permission.VIEW_SUMMARY,
            Permission.VIEW_EVIDENCE,
            Permission.VIEW_REPORTS,
            Permission.GENERATE_REPORTS,
            Permission.ASK_ASSISTANT,
        }
    ),
    # Directors read board material and ask the assistant; they do not browse raw registers.
    "board_member": frozenset({Permission.VIEW_SUMMARY, Permission.VIEW_REPORTS, Permission.ASK_ASSISTANT}),
}

ROLES = tuple(ROLE_PERMISSIONS)


def has_permission(role: str, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def permissions_for(role: str) -> list[str]:
    return sorted(p.value for p in ROLE_PERMISSIONS.get(role, frozenset()))


def hash_password(password: str) -> str:
    rounds = get_settings().bcrypt_rounds
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=rounds)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


_DUMMY_HASH: dict[int, str] = {}


def burn_password_check(password: str) -> None:
    """Spend the same bcrypt work as a real check so unknown accounts are not distinguishable by timing."""
    rounds = get_settings().bcrypt_rounds
    if rounds not in _DUMMY_HASH:
        _DUMMY_HASH[rounds] = bcrypt.hashpw(b"timing-equalizer", bcrypt.gensalt(rounds=rounds)).decode(
            "ascii"
        )
    verify_password(password, _DUMMY_HASH[rounds])


def new_token() -> tuple[str, str]:
    """Return ``(token, sha256_hex)``. Only the digest is persisted."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    return token, digest_token(token)


def digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
