from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.auth import JWT_ALGORITHM
from app.config import settings
from app.main import app

client = TestClient(app)


def login(email: str, password: str = "Password123!") -> str:
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "access_token" in data
    return data["access_token"]


def auth_headers(token: str, extra: dict | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    if extra:
        headers.update(extra)
    return headers


def test_login_valid_and_invalid_credentials():
    token = login("admin@acme.com")
    assert isinstance(token, str) and len(token) > 20

    bad_pw = client.post(
        "/auth/login", json={"email": "admin@acme.com", "password": "WrongPassword!"}
    )
    assert bad_pw.status_code == 401

    bad_user = client.post(
        "/auth/login", json={"email": "nobody@acme.com", "password": "Password123!"}
    )
    assert bad_user.status_code == 401


def test_missing_tampered_and_expired_jwt_rejected():
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/vendors").status_code == 401

    token = login("admin@acme.com")
    tampered = token[:-4] + "XXXX"
    assert client.get("/api/me", headers=auth_headers(tampered)).status_code == 401

    expired_payload = {
        "sub": "1",
        "user_id": 1,
        "email": "admin@acme.com",
        "tenant_id": "acme",
        "role": "admin",
        "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
    }
    expired_token = jwt.encode(
        expired_payload, settings.jwt_secret, algorithm=JWT_ALGORITHM
    )
    assert client.get("/api/me", headers=auth_headers(expired_token)).status_code == 401

    unknown_role_payload = {
        "sub": "1",
        "user_id": 1,
        "email": "admin@acme.com",
        "tenant_id": "acme",
        "role": "superadmin_hacker",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    unknown_role_token = jwt.encode(
        unknown_role_payload, settings.jwt_secret, algorithm=JWT_ALGORITHM
    )
    assert client.get("/api/me", headers=auth_headers(unknown_role_token)).status_code == 401


def test_tenant_isolation_and_spoof_headers_ignored():
    acme_token = login("admin@acme.com")

    # Passing tenant_id in query param or X-Tenant-ID header must be ignored
    resp = client.get(
        "/api/vendors?tenant_id=globex",
        headers=auth_headers(acme_token, {"X-Tenant-ID": "globex"}),
    )
    assert resp.status_code == 200
    vendor_names = [v["name"] for v in resp.json()["items"]]
    assert "Apex Steel Supply" in vendor_names
    assert "Globex Pacific Freight" not in vendor_names

    # Sales orders must also be strictly Acme
    sales_resp = client.get(
        "/api/sales?tenant_id=globex",
        headers=auth_headers(acme_token, {"X-Tenant-ID": "globex"}),
    )
    assert sales_resp.status_code == 200
    order_numbers = [o["order_number"] for o in sales_resp.json()["items"]]
    assert all(num.startswith("ACME-") for num in order_numbers)

    # Requesting Globex record IDs (101) as Acme must return 404
    assert client.get("/api/vendors/101", headers=auth_headers(acme_token)).status_code == 404
    assert client.get("/api/sales/101", headers=auth_headers(acme_token)).status_code == 404
    assert client.get("/api/purchases/101", headers=auth_headers(acme_token)).status_code == 404


def test_rbac_sales_manager():
    token = login("sales@acme.com")
    headers = auth_headers(token)

    assert client.get("/api/vendors", headers=headers).status_code == 403
    assert client.get("/api/purchases", headers=headers).status_code == 403

    sales = client.get("/api/sales", headers=headers)
    assert sales.status_code == 200
    assert len(sales.json()["items"]) > 0

    inv = client.get("/api/inventory", headers=headers)
    assert inv.status_code == 200
    for row in inv.json()["items"]:
        assert "unit_cost" not in row


def test_rbac_purchase_manager():
    token = login("purchase@acme.com")
    headers = auth_headers(token)

    assert client.get("/api/sales", headers=headers).status_code == 403

    vendors = client.get("/api/vendors", headers=headers)
    assert vendors.status_code == 200
    assert len(vendors.json()["items"]) > 0

    purchases = client.get("/api/purchases", headers=headers)
    assert purchases.status_code == 200
    assert len(purchases.json()["items"]) > 0


def test_rbac_inventory_viewer_and_column_stripping():
    token = login("inventory@acme.com")
    headers = auth_headers(token)

    assert client.get("/api/sales", headers=headers).status_code == 403
    assert client.get("/api/purchases", headers=headers).status_code == 403
    assert client.get("/api/vendors", headers=headers).status_code == 403

    inv = client.get("/api/inventory", headers=headers)
    assert inv.status_code == 200
    assert len(inv.json()["items"]) > 0
    for row in inv.json()["items"]:
        assert "quantity_on_hand" in row
        assert "unit_cost" not in row

    prods = client.get("/api/products", headers=headers)
    assert prods.status_code == 200
    assert len(prods.json()["items"]) > 0
    for row in prods.json()["items"]:
        assert "unit_price" in row
        assert "cost_price" not in row


def test_cors_preflight_allows_local_network_origin():
    resp = client.options(
        "/auth/login",
        headers={
            "Origin": "http://192.168.1.18:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://192.168.1.18:5173"
