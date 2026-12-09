from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import settings
from app.db import control_db_conn

router = APIRouter(prefix="/auth", tags=["auth"])
security = HTTPBearer(auto_error=False)
# security: hardcode HS256 so algorithm cannot be downgraded or overridden via env
JWT_ALGORITHM = "HS256"


class CurrentUser(BaseModel):
    sub: str
    user_id: int
    email: str
    tenant_id: str
    role: str
    full_name: str = ""


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: CurrentUser


def create_access_token(
    user_row: dict, expires_delta: Optional[timedelta] = None
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.jwt_expire_minutes))
    payload = {
        "sub": str(user_row["id"]),
        "user_id": user_row["id"],
        "email": user_row["email"],
        "tenant_id": user_row["tenant_id"],
        "role": user_row["role"],
        "full_name": user_row.get("full_name", ""),
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
        )
    try:
        # security: verify signature and expiration; tenant_id comes exclusively from verified JWT
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "tenant_id", "role", "exp"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        )

    tenant_id = payload.get("tenant_id")
    if tenant_id not in settings.tenant_db_map:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid tenant claim",
        )

    from app.rbac import ROLE_PERMISSIONS

    role = str(payload["role"])
    if role not in ROLE_PERMISSIONS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid role claim",
        )

    try:
        user_id = int(payload.get("user_id", payload["sub"]))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user claim",
        )

    return CurrentUser(
        sub=str(payload["sub"]),
        user_id=user_id,
        email=str(payload.get("email", "")),
        tenant_id=tenant_id,
        role=role,
        full_name=str(payload.get("full_name", "")),
    )


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest) -> TokenResponse:
    with control_db_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, tenant_id, email, password_hash, role, full_name, is_active "
                "FROM users WHERE email = %s LIMIT 1",
                (body.email,),
            )
            user_row = cur.fetchone()

        if not user_row or not user_row.get("is_active"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        password_ok = bcrypt.checkpw(
            body.password.encode("utf-8"),
            user_row["password_hash"].encode("utf-8"),
        )
        if not password_ok:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO audit_logs (tenant_id, user_id, action, resource) "
                "VALUES (%s, %s, %s, %s)",
                (user_row["tenant_id"], user_row["id"], "login", "auth"),
            )

    token = create_access_token(user_row)
    user = CurrentUser(
        sub=str(user_row["id"]),
        user_id=user_row["id"],
        email=user_row["email"],
        tenant_id=user_row["tenant_id"],
        role=user_row["role"],
        full_name=user_row["full_name"],
    )
    return TokenResponse(access_token=token, user=user)
