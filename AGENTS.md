# Shivaizer ERP AI Copilot — Architecture & Security Rules

These rules are immutable for all agent sessions in this repository.

## Stack
- **Backend**: Single FastAPI application (`backend/app/`)
- **Database**: MySQL 8.0 in Docker Compose (`docker-compose.yml`)
- **Frontend**: Vite + React (future phase)

## Database Topology
- **Control DB (`control_db`)**: `tenants`, `users`, `audit_logs`.
- **Tenant DBs (`tenant_acme`, `tenant_globex`)**: Separate database per tenant. Each contains `vendors`, `products`, `inventory`, `sales_orders`, `sales_items`, `purchase_orders`, `purchase_items`.
- **Engine Modes**: `DB_ENGINE=mysql` (per-client MySQL DBs) is the primary architecture; `DB_ENGINE=sqlite` (one SQLite file per DB: `control_db.sqlite`, `tenant_acme.sqlite`, `tenant_globex.sqlite`, opened with `uri=True` `?mode=ro` when `readonly=True`) is an automated test/local-dev fallback when MySQL is unavailable.

## Authentication & Tenant Isolation
- JWT claims must include `sub`, `tenant_id`, and `role`.
- Resolve `tenant_id` **ONLY** from verified JWT claims—never from request body, query parameters, custom headers (e.g., `X-Tenant-ID`), or LLM output.
- Each request gets a DB connection bound directly to the JWT's tenant database (`tenant_{tenant_id}`).
- AI read queries must use per-tenant read-only MySQL users (`erp_ro_acme`, `erp_ro_globex`), which have `SELECT`-only privileges scoped strictly to their own tenant database so the DB itself blocks cross-tenant reads.
- The API must never connect as `root` at runtime: `control_db` uses the least-privilege `erp_control` user (`SELECT` on `tenants`/`users`, `SELECT`/`INSERT` on `audit_logs`).

## RBAC
- Exactly 4 roles: `admin`, `sales_manager`, `purchase_manager`, `inventory_viewer`.
- One central RBAC permission matrix in `backend/app/rbac.py` defines allowed tables and columns per role.
- Enforce RBAC (table access + server-side column filtering) on every API endpoint and AI tool.

## SQL Safety & Code Style
- Never concatenate user or LLM strings into SQL; use parameterized queries and AST validation.
- Keep comments minimal: one-line `# security:` comments only where non-obvious.
