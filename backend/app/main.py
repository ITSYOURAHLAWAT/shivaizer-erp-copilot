from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from app.auth import CurrentUser, get_current_user, router as auth_router
from app.config import settings
from app.copilot import router as copilot_router
from app.db import tenant_db_conn
from app.rbac import (
    ROLE_PERMISSIONS,
    filter_columns,
    has_table_access,
    require_table_access,
)

app = FastAPI(title="Shivaizer ERP AI Copilot", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(copilot_router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/me")
def get_me(user: CurrentUser = Depends(get_current_user)) -> dict:
    allowed_tables = sorted(ROLE_PERMISSIONS.get(user.role, {}).keys())
    return {
        "user": user.model_dump(),
        "allowed_tables": allowed_tables,
    }


@app.get("/api/kpis")
def get_kpis(user: CurrentUser = Depends(get_current_user)) -> dict:
    kpis: dict = {"tenant_id": user.tenant_id}
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            if has_table_access(user.role, "sales_orders"):
                cur.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(total_amount), 0) AS total FROM sales_orders")
                row = cur.fetchone()
                kpis["sales_order_count"] = row["cnt"]
                kpis["total_sales_amount"] = float(row["total"])
            if has_table_access(user.role, "purchase_orders"):
                cur.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(total_amount), 0) AS total FROM purchase_orders")
                row = cur.fetchone()
                kpis["purchase_order_count"] = row["cnt"]
                kpis["total_purchase_amount"] = float(row["total"])
            if has_table_access(user.role, "inventory"):
                cur.execute(
                    "SELECT COUNT(*) AS cnt, COALESCE(SUM(quantity_on_hand <= reorder_level), 0) AS low_stock FROM inventory"
                )
                row = cur.fetchone()
                kpis["inventory_records"] = row["cnt"]
                kpis["low_stock_count"] = int(row["low_stock"])
            if has_table_access(user.role, "vendors"):
                cur.execute("SELECT COUNT(*) AS cnt FROM vendors")
                kpis["vendor_count"] = cur.fetchone()["cnt"]
            if has_table_access(user.role, "products"):
                cur.execute("SELECT COUNT(*) AS cnt FROM products")
                kpis["product_count"] = cur.fetchone()["cnt"]
    return kpis


@app.get("/api/vendors")
def list_vendors(user: CurrentUser = Depends(require_table_access("vendors"))) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM vendors ORDER BY id")
            rows = cur.fetchall()
    return {"items": filter_columns(user.role, "vendors", rows)}


@app.get("/api/vendors/{vendor_id}")
def get_vendor(
    vendor_id: int,
    user: CurrentUser = Depends(require_table_access("vendors")),
) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM vendors WHERE id = %s", (vendor_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vendor not found")
    return filter_columns(user.role, "vendors", row)


@app.get("/api/products")
def list_products(user: CurrentUser = Depends(require_table_access("products"))) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM products ORDER BY id")
            rows = cur.fetchall()
    return {"items": filter_columns(user.role, "products", rows)}


@app.get("/api/products/{product_id}")
def get_product(
    product_id: int,
    user: CurrentUser = Depends(require_table_access("products")),
) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM products WHERE id = %s", (product_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return filter_columns(user.role, "products", row)


@app.get("/api/inventory")
def list_inventory(user: CurrentUser = Depends(require_table_access("inventory"))) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM inventory ORDER BY id")
            rows = cur.fetchall()
    return {"items": filter_columns(user.role, "inventory", rows)}


@app.get("/api/inventory/{inventory_id}")
def get_inventory_item(
    inventory_id: int,
    user: CurrentUser = Depends(require_table_access("inventory")),
) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM inventory WHERE id = %s", (inventory_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory item not found")
    return filter_columns(user.role, "inventory", row)


@app.get("/api/sales")
def list_sales(user: CurrentUser = Depends(require_table_access("sales_orders"))) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM sales_orders ORDER BY id")
            rows = cur.fetchall()
    return {"items": filter_columns(user.role, "sales_orders", rows)}


@app.get("/api/sales/{order_id}")
def get_sale(
    order_id: int,
    user: CurrentUser = Depends(require_table_access("sales_orders")),
) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM sales_orders WHERE id = %s", (order_id,))
            order = cur.fetchone()
            if not order:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sales order not found")
            result = filter_columns(user.role, "sales_orders", order)
            if has_table_access(user.role, "sales_items"):
                cur.execute("SELECT * FROM sales_items WHERE sales_order_id = %s ORDER BY id", (order_id,))
                result["items"] = filter_columns(user.role, "sales_items", cur.fetchall())
    return result


@app.get("/api/purchases")
def list_purchases(user: CurrentUser = Depends(require_table_access("purchase_orders"))) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM purchase_orders ORDER BY id")
            rows = cur.fetchall()
    return {"items": filter_columns(user.role, "purchase_orders", rows)}


@app.get("/api/purchases/{po_id}")
def get_purchase(
    po_id: int,
    user: CurrentUser = Depends(require_table_access("purchase_orders")),
) -> dict:
    with tenant_db_conn(user.tenant_id, readonly=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM purchase_orders WHERE id = %s", (po_id,))
            po = cur.fetchone()
            if not po:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found")
            result = filter_columns(user.role, "purchase_orders", po)
            if has_table_access(user.role, "purchase_items"):
                cur.execute("SELECT * FROM purchase_items WHERE purchase_order_id = %s ORDER BY id", (po_id,))
                result["items"] = filter_columns(user.role, "purchase_items", cur.fetchall())
    return result
