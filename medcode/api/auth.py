"""Bearer-token authentication and role-based authorisation (FR-007, SV018).

Tokens are supplied by the operator through ``MEDCODE_API_KEYS`` (JSON object
token -> role) and/or ``MEDCODE_ADMIN_TOKEN``. Tokens are compared in constant
time, never logged, and never echoed. When no key is configured every protected
route fails closed with ``AUTH_NOT_CONFIGURED``.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass

from fastapi import Request

from ..domain.enums import Role, role_at_least
from ..errors import AuthRequired, Forbidden, ServiceUnavailable


@dataclass(frozen=True)
class Principal:
    actor: str
    role: Role


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


def authenticate(request: Request, api_keys: dict[str, str]) -> Principal:
    if not api_keys:
        raise ServiceUnavailable("API authentication is not configured (MEDCODE_API_KEYS is empty); refusing all requests",
                                 detail={"reason_code": "AUTH_NOT_CONFIGURED"})
    token = _bearer(request)
    if not token:
        raise AuthRequired("bearer token required", detail={})
    role_name: str | None = None
    for key, role in api_keys.items():
        if hmac.compare_digest(key.encode("utf-8"), token.encode("utf-8")):
            role_name = role
            break
    if role_name is None:
        raise AuthRequired("invalid or unknown token", detail={})
    try:
        role = Role(role_name)
    except ValueError as exc:
        raise ServiceUnavailable("configured role is invalid", detail={"role": role_name}) from exc
    return Principal(actor=f"token:{role.value}", role=role)


def require_role(principal: Principal, minimum: Role) -> None:
    if not role_at_least(principal.role, minimum):
        raise Forbidden(f"requires role {minimum.value} or higher", detail={"required_role": minimum.value, "actual_role": principal.role.value})
