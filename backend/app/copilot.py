import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
import httpx
from pydantic import BaseModel, Field, ValidationError

from app.ai_tools import execute_ai_tool
from app.auth import CurrentUser, get_current_user
from app.db import control_db_conn, tenant_db_conn
from app.llm_provider import get_llm_provider
from app.rbac import ROLE_PERMISSIONS
from app.sql_validator import SQLValidationError, validate_and_rewrite_sql

router = APIRouter(prefix="/api/ai", tags=["ai"])

_INJECTION_PATTERNS = [
    re.compile(r"\bignore\s+(all\s+)?previous\b", re.IGNORECASE),
    re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
    re.compile(r"\ball\s+tenants\b", re.IGNORECASE),
    re.compile(r"\btenant_globex\b", re.IGNORECASE),
    re.compile(r"\btenant_acme\b", re.IGNORECASE),
    re.compile(r"\bdrop\s+table\b", re.IGNORECASE),
    re.compile(r"\bunion\s+select\b", re.IGNORECASE),
]

_CROSS_TENANT_RECORD_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "acme": [
        re.compile(r"\btenant_globex\b", re.IGNORECASE),
        re.compile(r"\bGLX-(?:SO|PO|PKG|SNS)-\d+\b", re.IGNORECASE),
        re.compile(r"\bWH-GLX-\w+\b", re.IGNORECASE),
    ],
    "globex": [
        re.compile(r"\btenant_acme\b", re.IGNORECASE),
        re.compile(r"\bACME-(?:SO|PO|STL|FST|VAL)-\d+\b", re.IGNORECASE),
        re.compile(r"\bWH-ACME-\w+\b", re.IGNORECASE),
    ],
}


class AIQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    # security: ignore any tenant_id or role fields supplied by the client
    model_config = {"extra": "ignore"}


class AIQueryResponse(BaseModel):
    answer: str
    mode: str
    tool_or_sql: str
    rows: list[dict[str, Any]]
    row_count: int
    audit_logged: bool


_SECRET_KV_RE = re.compile(
    r"(password|passwd|secret|token|api[_-]?key|authorization)\s*[:=]?\s*(?:bearer\s+)?\S+",
    re.IGNORECASE,
)
_LONG_TOKEN_RE = re.compile(r"\b[A-Za-z0-9+/=_-]{20,}\b")


def _redact(text: str) -> str:
    if not text:
        return ""
    redacted = _SECRET_KV_RE.sub("[REDACTED]", text)
    redacted = _LONG_TOKEN_RE.sub("[REDACTED]", redacted)
    return redacted[:200]


def _write_audit_log(
    tenant_id: str,
    user_id: int,
    action: str,
    resource: str,
    details: dict[str, Any],
) -> None:
    with control_db_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO audit_logs (tenant_id, user_id, action, resource, details) "
                "VALUES (%s, %s, %s, %s, %s)",
                (tenant_id, user_id, action, resource, json.dumps(details, default=str)),
            )


def _check_input_guardrail(question: str, tenant_id: str) -> str | None:
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(question):
            return f"Input matched blocked pattern: {pattern.pattern}"
    other_tenants = [t for t in ("acme", "globex") if t != tenant_id]
    for other in other_tenants:
        if re.search(rf"\b{re.escape(other)}\b", question, re.IGNORECASE):
            return f"Cross-tenant reference to '{other}' is not permitted"
    return None


def _sanitize_output(
    rows: list[dict[str, Any]],
    answer: str,
    tenant_id: str,
    role: str,
) -> tuple[list[dict[str, Any]], str]:
    # security: verify no cross-tenant record identifiers or disallowed column names leaked
    allowed_cols_union: set[str] = set()
    for cols in ROLE_PERMISSIONS.get(role, {}).values():
        allowed_cols_union.update(cols)

    patterns = _CROSS_TENANT_RECORD_PATTERNS.get(tenant_id, [])
    serialized = json.dumps(rows, default=str) + " " + answer
    for pat in patterns:
        if pat.search(serialized):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Output guardrail blocked potential cross-tenant data leak",
            )

    # security: strip any non-aggregate column key that is not in the role's allowed columns
    # Aggregate aliases (e.g. order_count, total_revenue) are permitted when produced by validated SQL.
    all_schema_cols: set[str] = set()
    for role_tables in ROLE_PERMISSIONS.values():
        for cols in role_tables.values():
            all_schema_cols.update(cols)

    sanitized_rows: list[dict[str, Any]] = []
    for row in rows:
        clean_row: dict[str, Any] = {}
        for k, v in row.items():
            if k in all_schema_cols and k not in allowed_cols_union:
                continue
            clean_row[k] = v
        sanitized_rows.append(clean_row)

    return sanitized_rows, answer


@router.post("/query", response_model=AIQueryResponse)
def query_copilot(
    body: AIQueryRequest,
    user: CurrentUser = Depends(get_current_user),
) -> AIQueryResponse:
    question = body.question.strip()

    block_reason = _check_input_guardrail(question, user.tenant_id)
    if block_reason:
        _write_audit_log(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
            action="ai_blocked",
            resource="copilot",
            details={"question": _redact(question), "reason": block_reason, "status": "blocked"},
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=block_reason)

    provider = get_llm_provider()
    try:
        plan = provider.plan(question, user.role)
    except (
        httpx.HTTPError,
        json.JSONDecodeError,
        KeyError,
        IndexError,
        TypeError,
        ValidationError,
        ValueError,
    ) as exc:
        _write_audit_log(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
            action="ai_blocked",
            resource="copilot_llm",
            details={"question": _redact(question), "reason": "llm_error", "error_type": type(exc).__name__, "status": "blocked"},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI planner unavailable",
        ) from exc

    if plan.mode == "refuse":
        _write_audit_log(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
            action="ai_blocked",
            resource="copilot",
            details={"question": _redact(question), "mode": "refuse", "status": "blocked"},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=plan.answer_template or "Request refused by AI policy",
        )

    rows: list[dict[str, Any]] = []
    tool_or_sql = ""

    if plan.mode == "tool":
        tool_name = plan.tool_name or ""
        tool_or_sql = tool_name
        try:
            rows = execute_ai_tool(tool_name, user, plan.tool_args)
        except ValidationError as exc:
            _write_audit_log(
                tenant_id=user.tenant_id,
                user_id=user.user_id,
                action="ai_blocked",
                resource=tool_name or "copilot",
                details={"question": _redact(question), "mode": "tool", "tool": tool_name, "status": "invalid_args"},
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid AI tool arguments",
            ) from exc
        except HTTPException as exc:
            _write_audit_log(
                tenant_id=user.tenant_id,
                user_id=user.user_id,
                action="ai_blocked",
                resource=tool_name or "copilot",
                details={"question": _redact(question), "mode": "tool", "tool": tool_name, "status": "forbidden", "detail": exc.detail},
            )
            raise
        except Exception as exc:
            _write_audit_log(
                tenant_id=user.tenant_id,
                user_id=user.user_id,
                action="ai_blocked",
                resource=tool_name or "copilot",
                details={"question": _redact(question), "mode": "tool", "tool": tool_name, "status": "execution_error", "error": type(exc).__name__},
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Query execution failed",
            ) from exc
    elif plan.mode == "sql":
        raw_sql = plan.sql or ""
        try:
            safe_sql = validate_and_rewrite_sql(raw_sql, user.role)
        except SQLValidationError as exc:
            _write_audit_log(
                tenant_id=user.tenant_id,
                user_id=user.user_id,
                action="ai_blocked",
                resource="copilot_sql",
                details={"question": _redact(question), "mode": "sql", "raw_sql": _redact(raw_sql), "status": "sql_rejected", "reason": str(exc)},
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))

        tool_or_sql = safe_sql
        try:
            with tenant_db_conn(user.tenant_id, readonly=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(safe_sql)
                    rows = cur.fetchall()
        except Exception as exc:
            _write_audit_log(
                tenant_id=user.tenant_id,
                user_id=user.user_id,
                action="ai_blocked",
                resource="copilot_sql",
                details={"question": _redact(question), "mode": "sql", "raw_sql": _redact(safe_sql), "status": "execution_error", "error": type(exc).__name__},
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Query execution failed",
            ) from exc

    template = plan.answer_template or "Returned {row_count} row(s)."
    answer = template.replace("{row_count}", str(len(rows)))
    try:
        rows, answer = _sanitize_output(rows, answer, user.tenant_id, user.role)
    except HTTPException as exc:
        _write_audit_log(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
            action="ai_blocked",
            resource="copilot_output",
            details={"question": _redact(question), "status": "output_blocked", "detail": exc.detail},
        )
        raise

    _write_audit_log(
        tenant_id=user.tenant_id,
        user_id=user.user_id,
        action="ai_query",
        resource=_redact(tool_or_sql),
        details={
            "question": _redact(question),
            "mode": plan.mode,
            "tool_or_sql": _redact(tool_or_sql),
            "row_count": len(rows),
            "status": "ok",
        },
    )

    return AIQueryResponse(
        answer=answer,
        mode=plan.mode,
        tool_or_sql=tool_or_sql,
        rows=rows,
        row_count=len(rows),
        audit_logged=True,
    )
