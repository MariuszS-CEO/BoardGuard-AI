"""Workspace administration: users and roles, and the tenant audit log."""

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.deps import AuditViewer, DbSession, UserManager, get_scoped, record_audit
from app.models import AuditLog, User
from app.schemas import AuditLogOut, UserCreate, UserOut, UserUpdate
from app.security import ROLE_PERMISSIONS, hash_password

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/roles")
def roles(_: UserManager) -> dict[str, list[str]]:
    return {role: sorted(p.value for p in perms) for role, perms in ROLE_PERMISSIONS.items()}


@router.get("/users", response_model=list[UserOut])
def list_users(principal: UserManager, db: DbSession) -> list[User]:
    return list(db.scalars(select(User).where(User.tenant_id == principal.tenant_id).order_by(User.email)))


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, principal: UserManager, db: DbSession) -> User:
    email = body.email.lower()
    if db.scalar(select(User).where(User.tenant_id == principal.tenant_id, User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists")
    user = User(
        tenant_id=principal.tenant_id,
        email=email,
        display_name=body.display_name,
        title=body.title,
        role=body.role,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()
    record_audit(db, principal, "user.created", "user", str(user.id), {"role": body.role})
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, principal: UserManager, db: DbSession) -> User:
    user = get_scoped(db, User, user_id, principal.tenant_id)
    if user.id == principal.user.id and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot remove your own admin access")
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(user, key, value)
    record_audit(db, principal, "user.updated", "user", str(user.id), changes)
    db.commit()
    return user


@router.get("/audit-log", response_model=list[AuditLogOut])
def audit_log(principal: AuditViewer, db: DbSession, limit: int = 100) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.tenant_id == principal.tenant_id)
            .order_by(AuditLog.created_at.desc())
            .limit(min(max(limit, 1), 500))
        )
    )
