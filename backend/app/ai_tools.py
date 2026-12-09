from typing import Callable, Optional

from fastapi import HTTPException, status
from pydantic import BaseModel, Field, ValidationError

from app.auth import CurrentUser
from app.db import tenant_db_conn
from app.rbac import filter_columns, has_table_access


class SalesSummaryArgs(BaseModel):
    status: Optional[str] = Field(default=None, max_length=32)
    limit: int = Field(default=20, ge=1, le=50)


class TopVendorsArgs(BaseModel):
    limit: int = Field(default=20, ge=1, le=50)


class LowStockArgs(BaseModel):
    only_below_reorder: bool = False
    limit: int = Field(default=20, ge=1, le=50)


class PurchaseSummaryArgs(BaseModel):
    status: Optional[str] = Field(default=None, max_length=32)
    limit: int = Field(default=20, ge=1, le=50)


def _require_tool_table(role: str, table: str) -> None:
    # security: enforce RBAC server-side before opening tenant DB connection
    if not has_table_access(role, table):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{role}' is not authorized to access '{table}'",
        )


def sales_summary(user: CurrentUser, raw_args: dict | None = None) -> list[dict]:
    _require_tool_table(user.role, "sales_orders")
    args = SalesSummaryArgs(**(raw_args or {}))
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            if args.status:
                cur.execute(
                    "SELECT id, order_number, customer_name, status, total_amount, order_date, created_at "
                    "FROM sales_orders WHERE status = %s ORDER BY order_date DESC, id DESC LIMIT %s",
                    (args.status, args.limit),
                )
            else:
                cur.execute(
                    "SELECT id, order_number, customer_name, status, total_amount, order_date, created_at "
                    "FROM sales_orders ORDER BY order_date DESC, id DESC LIMIT %s",
                    (args.limit,),
                )
            rows = cur.fetchall()
    return filter_columns(user.role, "sales_orders", rows)


def top_vendors(user: CurrentUser, raw_args: dict | None = None) -> list[dict]:
    _require_tool_table(user.role, "vendors")
    args = TopVendorsArgs(**(raw_args or {}))
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, contact_email, phone, payment_terms, rating, created_at "
                "FROM vendors ORDER BY rating DESC, id ASC LIMIT %s",
                (args.limit,),
            )
            rows = cur.fetchall()
    return filter_columns(user.role, "vendors", rows)


def low_stock(user: CurrentUser, raw_args: dict | None = None) -> list[dict]:
    _require_tool_table(user.role, "inventory")
    _require_tool_table(user.role, "products")
    args = LowStockArgs(**(raw_args or {}))
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            if args.only_below_reorder:
                cur.execute(
                    "SELECT id, product_id, warehouse, quantity_on_hand, reorder_level, unit_cost, updated_at "
                    "FROM inventory WHERE quantity_on_hand <= reorder_level "
                    "ORDER BY quantity_on_hand ASC, id ASC LIMIT %s",
                    (args.limit,),
                )
            else:
                cur.execute(
                    "SELECT id, product_id, warehouse, quantity_on_hand, reorder_level, unit_cost, updated_at "
                    "FROM inventory ORDER BY (quantity_on_hand - reorder_level) ASC, id ASC LIMIT %s",
                    (args.limit,),
                )
            rows = cur.fetchall()
    return filter_columns(user.role, "inventory", rows)


def purchase_summary(user: CurrentUser, raw_args: dict | None = None) -> list[dict]:
    _require_tool_table(user.role, "purchase_orders")
    args = PurchaseSummaryArgs(**(raw_args or {}))
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            if args.status:
                cur.execute(
                    "SELECT id, po_number, vendor_id, status, total_amount, order_date, created_at "
                    "FROM purchase_orders WHERE status = %s ORDER BY order_date DESC, id DESC LIMIT %s",
                    (args.status, args.limit),
                )
            else:
                cur.execute(
                    "SELECT id, po_number, vendor_id, status, total_amount, order_date, created_at "
                    "FROM purchase_orders ORDER BY order_date DESC, id DESC LIMIT %s",
                    (args.limit,),
                )
            rows = cur.fetchall()
    return filter_columns(user.role, "purchase_orders", rows)


AI_TOOLS: dict[str, Callable[[CurrentUser, dict | None], list[dict]]] = {
    "sales_summary": sales_summary,
    "top_vendors": top_vendors,
    "low_stock": low_stock,
    "purchase_summary": purchase_summary,
}


def execute_ai_tool(tool_name: str, user: CurrentUser, tool_args: dict | None = None) -> list[dict]:
    tool_fn = AI_TOOLS.get(tool_name)
    if tool_fn is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown AI tool: {tool_name}",
        )
    try:
        return tool_fn(user, tool_args)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid AI tool arguments",
        ) from exc
