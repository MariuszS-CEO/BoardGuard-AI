"""Request-scoped dependencies: authentication, authorization, tenant scoping and audit logging."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Base, get_db
from app.models import ApiToken, AuditLog, Tenant, User
from app.security import Permission, digest_token, has_permission

bearer = HTTPBearer(auto_error=False)
DbSession = Annotated[Session, Depends(get_db)]


def as_utc(value: datetime) -> datetime:
    """SQLite drops tzinfo; treat naive values from the database as UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Principal:
    user: User
    tenant: Tenant
    token_id: uuid.UUID
    ip_address: str | None

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.user.tenant_id

    @property
    def role(self) -> str:
        return self.user.role

    def can(self, permission: Permission) -> bool:
        return has_permission(self.role, permission)


_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_principal(
    request: Request,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _UNAUTHORIZED
    token = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest_token(credentials.credentials)))
    if token is None or token.revoked_at is not None or as_utc(token.expires_at) <= datetime.now(UTC):
        raise _UNAUTHORIZED
    user = db.get(User, token.user_id)
    if user is None or not user.is_active or user.tenant_id != token.tenant_id:
        raise _UNAUTHORIZED
    tenant = db.get(Tenant, user.tenant_id)
    if tenant is None:
        raise _UNAUTHORIZED
    client = request.client.host if request.client else None
    return Principal(user=user, tenant=tenant, token_id=token.id, ip_address=client)


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def require(permission: Permission) -> Callable[..., Principal]:
    def checker(principal: CurrentPrincipal) -> Principal:
        if not principal.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Role '{principal.role}' lacks '{permission}'")
        return principal

    return checker


SummaryViewer = Annotated[Principal, Depends(require(Permission.VIEW_SUMMARY))]
EvidenceViewer = Annotated[Principal, Depends(require(Permission.VIEW_EVIDENCE))]
ReportViewer = Annotated[Principal, Depends(require(Permission.VIEW_REPORTS))]
ReportGenerator = Annotated[Principal, Depends(require(Permission.GENERATE_REPORTS))]
AssistantUser = Annotated[Principal, Depends(require(Permission.ASK_ASSISTANT))]
AuditViewer = Annotated[Principal, Depends(require(Permission.VIEW_AUDIT_LOG))]
UserManager = Annotated[Principal, Depends(require(Permission.MANAGE_USERS))]


def get_scoped[M: Base](db: Session, model: type[M], obj_id: uuid.UUID, tenant_id: uuid.UUID) -> M:
    """Load a tenant-owned row or raise 404 (never 403, so other tenants' ids are not confirmed)."""
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "tenant_id", None) != tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} not found")
    return obj


def record_audit(
    db: Session,
    principal: Principal | None,
    action: str,
    entity: str,
    entity_id: str | None = None,
    detail: dict[str, Any] | None = None,
    *,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> None:
    """Append an audit event to the session; the caller's commit makes it durable with the change."""
    db.add(
        AuditLog(
            tenant_id=principal.tenant_id if principal else tenant_id,
            user_id=principal.user.id if principal else user_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            detail=detail or {},
            ip_address=principal.ip_address if principal else ip_address,
        )
    )
