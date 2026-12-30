from typing import Any
from uuid import UUID

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.core.supabase_client import get_optional_supabase_client

ALLOWED_REVIEWER_ROLES = frozenset({"reviewer", "approver", "admin"})
ALLOWED_VIEWER_ROLES = frozenset({"viewer"})


class AuthenticatedUser(BaseModel):
    """Verified user identity extracted from a Supabase Auth access token."""

    user_id: UUID
    email: str | None = None
    role: str | None = None
    app_metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def is_admin(self) -> bool:
        """Return True if the user holds an admin role in app_metadata."""
        meta_role = self.app_metadata.get("role")
        if isinstance(meta_role, str) and meta_role.lower() == "admin":
            return True
        meta_roles = self.app_metadata.get("roles")
        if isinstance(meta_roles, list) and any(
            isinstance(r, str) and r.lower() == "admin" for r in meta_roles
        ):
            return True
        return isinstance(self.role, str) and self.role.lower() == "admin"

    @property
    def is_reviewer(self) -> bool:
        """Return True if the user holds a reviewer, approver, or admin role in app_metadata."""
        meta_role = self.app_metadata.get("role")
        if isinstance(meta_role, str) and meta_role.lower() in ALLOWED_REVIEWER_ROLES:
            return True
        meta_roles = self.app_metadata.get("roles")
        if isinstance(meta_roles, list) and any(
            isinstance(r, str) and r.lower() in ALLOWED_REVIEWER_ROLES for r in meta_roles
        ):
            return True
        return isinstance(self.role, str) and self.role.lower() in ALLOWED_REVIEWER_ROLES

    @property
    def is_viewer(self) -> bool:
        """Return True when the user is explicitly scoped to the read-only viewer role."""
        if self.is_reviewer:
            return False
        meta_role = self.app_metadata.get("role")
        if isinstance(meta_role, str) and meta_role.lower() in ALLOWED_VIEWER_ROLES:
            return True
        meta_roles = self.app_metadata.get("roles")
        if isinstance(meta_roles, list) and any(
            isinstance(r, str) and r.lower() in ALLOWED_VIEWER_ROLES for r in meta_roles
        ):
            return True
        return isinstance(self.role, str) and self.role.lower() in ALLOWED_VIEWER_ROLES

    @property
    def can_contribute(self) -> bool:
        """Return True if the user is allowed to upload and submit documents."""
        return not self.is_viewer

    @property
    def product_role(self) -> str:
        """Return the canonical product workspace role: approver, viewer, or contributor."""
        if self.is_reviewer:
            return "approver"
        if self.is_viewer:
            return "viewer"
        return "contributor"


def extract_bearer_token(authorization: str | None) -> str:
    """Extract and validate the Bearer token from an Authorization header."""
    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=401,
            detail="Invalid Authorization header format",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return parts[1].strip()


def verify_supabase_access_token(token: str) -> AuthenticatedUser:
    """Verify a Supabase Auth JWT access token via Supabase Auth and return user identity."""
    client = get_optional_supabase_client()
    if client is None:
        raise HTTPException(
            status_code=503,
            detail="Authentication service is not configured",
        )

    try:
        response = client.auth.get_user(token)
    except Exception as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = getattr(response, "user", None) if response is not None else None
    if user is None or not getattr(user, "id", None):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_uuid = UUID(str(user.id))
    except ValueError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid user identifier in access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    app_metadata = getattr(user, "app_metadata", None) or {}
    if not isinstance(app_metadata, dict):
        app_metadata = {}

    meta_role = app_metadata.get("role")
    resolved_role = meta_role if isinstance(meta_role, str) else getattr(user, "role", None)

    return AuthenticatedUser(
        user_id=user_uuid,
        email=getattr(user, "email", None),
        role=resolved_role,
        app_metadata=app_metadata,
    )


def get_current_user(authorization: str | None = Header(default=None)) -> AuthenticatedUser:
    """FastAPI dependency that requires a valid Supabase Auth Bearer token."""
    token = extract_bearer_token(authorization)
    return verify_supabase_access_token(token)


def require_contributor(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """FastAPI dependency requiring an authenticated user permitted to contribute documents."""
    if not current_user.can_contribute:
        raise HTTPException(
            status_code=403,
            detail="Viewer role is read-only and cannot upload or submit documents",
        )
    return current_user


def require_reviewer(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """FastAPI dependency requiring an authenticated user with reviewer, approver, or admin role."""
    if not current_user.is_reviewer:
        raise HTTPException(
            status_code=403,
            detail="Reviewer, approver, or admin role is required for this action",
        )
    return current_user
