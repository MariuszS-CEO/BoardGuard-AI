"""Login, logout and the current user."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.config import get_settings
from app.deps import CurrentPrincipal, DbSession, as_utc, record_audit
from app.models import ApiToken, Tenant, User
from app.schemas import LoginRequest, LoginResponse, MeResponse, UserOut
from app.security import burn_password_check, new_token, permissions_for, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
_BAD_LOGIN = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid tenant, email or password")


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, request: Request, db: DbSession) -> LoginResponse:
    settings = get_settings()
    now = datetime.now(UTC)
    tenant = db.scalar(select(Tenant).where(Tenant.slug == body.tenant.lower()))
    user = (
        db.scalar(select(User).where(User.tenant_id == tenant.id, User.email == body.email.lower()))
        if tenant
        else None
    )
    ip = request.client.host if request.client else None
    if tenant is None or user is None or not user.is_active:
        burn_password_check(body.password)
        raise _BAD_LOGIN
    if user.locked_until and as_utc(user.locked_until) > now:
        burn_password_check(body.password)
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Account temporarily locked; try again later")
    if not verify_password(body.password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= settings.login_max_failures:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            user.failed_logins = 0
        record_audit(
            db,
            None,
            "auth.login_failed",
            "user",
            str(user.id),
            tenant_id=tenant.id,
            user_id=user.id,
            ip_address=ip,
        )
        db.commit()
        raise _BAD_LOGIN
    user.failed_logins = 0
    user.locked_until = None
    token, digest = new_token()
    expires = now + timedelta(hours=settings.token_ttl_hours)
    db.add(ApiToken(tenant_id=tenant.id, user_id=user.id, token_hash=digest, expires_at=expires))
    record_audit(
        db, None, "auth.login", "user", str(user.id), tenant_id=tenant.id, user_id=user.id, ip_address=ip
    )
    db.commit()
    return LoginResponse(
        access_token=token,
        expires_at=expires,
        user=UserOut.model_validate(user),
        tenant_name=tenant.name,
        tenant_slug=tenant.slug,
        is_sample=tenant.is_sample,
        permissions=permissions_for(user.role),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(principal: CurrentPrincipal, db: DbSession) -> None:
    token = db.get(ApiToken, principal.token_id)
    if token is not None:
        token.revoked_at = datetime.now(UTC)
    record_audit(db, principal, "auth.logout", "user", str(principal.user.id))
    db.commit()


@router.get("/me", response_model=MeResponse)
def me(principal: CurrentPrincipal) -> MeResponse:
    return MeResponse(
        user=UserOut.model_validate(principal.user),
        tenant_name=principal.tenant.name,
        tenant_slug=principal.tenant.slug,
        is_sample=principal.tenant.is_sample,
        permissions=permissions_for(principal.role),
    )
