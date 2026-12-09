from fastapi import Depends, HTTPException, status

from app.auth import CurrentUser, get_current_user

# security: single source of truth for role -> table -> allowed columns
ROLE_PERMISSIONS: dict[str, dict[str, set[str]]] = {
    "admin": {
        "vendors": {"id", "name", "contact_email", "phone", "payment_terms", "rating", "created_at"},
        "products": {"id", "sku", "name", "category", "unit_price", "cost_price", "vendor_id", "created_at"},
        "inventory": {"id", "product_id", "warehouse", "quantity_on_hand", "reorder_level", "unit_cost", "updated_at"},
        "sales_orders": {"id", "order_number", "customer_name", "status", "total_amount", "order_date", "created_at"},
        "sales_items": {"id", "sales_order_id", "product_id", "quantity", "unit_price", "line_total"},
        "purchase_orders": {"id", "po_number", "vendor_id", "status", "total_amount", "order_date", "created_at"},
        "purchase_items": {"id", "purchase_order_id", "product_id", "quantity", "unit_cost", "line_total"},
    },
    "sales_manager": {
        "products": {"id", "sku", "name", "category", "unit_price", "vendor_id", "created_at"},
        "inventory": {"id", "product_id", "warehouse", "quantity_on_hand", "reorder_level", "updated_at"},
        "sales_orders": {"id", "order_number", "customer_name", "status", "total_amount", "order_date", "created_at"},
        "sales_items": {"id", "sales_order_id", "product_id", "quantity", "unit_price", "line_total"},
    },
    "purchase_manager": {
        "vendors": {"id", "name", "contact_email", "phone", "payment_terms", "rating", "created_at"},
        "products": {"id", "sku", "name", "category", "unit_price", "cost_price", "vendor_id", "created_at"},
        "inventory": {"id", "product_id", "warehouse", "quantity_on_hand", "reorder_level", "unit_cost", "updated_at"},
        "purchase_orders": {"id", "po_number", "vendor_id", "status", "total_amount", "order_date", "created_at"},
        "purchase_items": {"id", "purchase_order_id", "product_id", "quantity", "unit_cost", "line_total"},
    },
    "inventory_viewer": {
        "products": {"id", "sku", "name", "category", "unit_price", "vendor_id", "created_at"},
        "inventory": {"id", "product_id", "warehouse", "quantity_on_hand", "reorder_level", "updated_at"},
    },
}


def has_table_access(role: str, table: str) -> bool:
    return table in ROLE_PERMISSIONS.get(role, {})


def get_allowed_columns(role: str, table: str) -> set[str]:
    return ROLE_PERMISSIONS.get(role, {}).get(table, set())


def require_table_access(table: str):
    def _dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not has_table_access(user.role, table):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' does not have access to '{table}'",
            )
        return user

    return _dependency


def filter_columns(role: str, table: str, data: list[dict] | dict) -> list[dict] | dict:
    allowed = get_allowed_columns(role, table)
    if isinstance(data, list):
        return [{k: v for k, v in row.items() if k in allowed} for row in data]
    return {k: v for k, v in data.items() if k in allowed}
