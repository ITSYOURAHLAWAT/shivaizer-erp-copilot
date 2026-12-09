import React from "react";
import type { ApiErrorPayload, KpisResponse, ModuleConfig } from "../types";

interface DashboardContentProps {
  activeModule: ModuleConfig;
  isLocked: boolean;
  role: string;
  tenantId: string;
  kpis: KpisResponse | null;
  rows: Record<string, unknown>[];
  loading: boolean;
  error: ApiErrorPayload | null;
  forbiddenProbeResult: ApiErrorPayload | null;
  probing403: boolean;
  onTestBackend403: () => void;
}

const formatCurrency = (val?: number) => {
  if (val === undefined || val === null) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  }).format(val);
};

const formatCell = (val: unknown): string => {
  if (val === null || val === undefined) return "—";
  if (typeof val === "object") return JSON.stringify(val);
  return String(val);
};

export const DashboardContent: React.FC<DashboardContentProps> = ({
  activeModule,
  isLocked,
  role,
  tenantId,
  kpis,
  rows,
  loading,
  error,
  forbiddenProbeResult,
  probing403,
  onTestBackend403,
}) => {
  if (isLocked) {
    return (
      <section className="panel rbac-locked-panel">
        <div className="locked-header">
          <span className="locked-icon">&#128274;</span>
          <div>
            <h2>{activeModule.label} — Access Restricted</h2>
            <p className="muted">
              Role <code>{role}</code> on tenant <code>{tenantId}</code> does not have
              permission to access table <code>{activeModule.table}</code>.
            </p>
          </div>
        </div>

        <div className="rbac-notice-box">
          <strong>Backend RBAC Enforcement:</strong> The API enforces table-level access
          via <code>require_table_access("{activeModule.table}")</code> in{" "}
          <code>backend/app/rbac.py</code>. UI tab locking is purely visual; the server
          rejects unauthorized requests with HTTP 403.
        </div>

        <div className="probe-actions">
          <button
            type="button"
            className="btn-danger"
            onClick={onTestBackend403}
            disabled={probing403}
          >
            {probing403
              ? "Calling Backend..."
              : `Test Backend 403 (GET ${activeModule.endpoint})`}
          </button>
        </div>

        {forbiddenProbeResult && (
          <div className="probe-result">
            <div className="probe-status">
              HTTP {forbiddenProbeResult.status} Forbidden
            </div>
            <pre>{JSON.stringify(forbiddenProbeResult, null, 2)}</pre>
          </div>
        )}
      </section>
    );
  }

  if (loading) {
    return (
      <section className="panel">
        <div className="loading-state">Loading {activeModule.label}...</div>
      </section>
    );
  }

  if (error) {
    return (
      <section className="panel">
        <div className="banner-error">
          <strong>HTTP {error.status}:</strong> {error.detail}
        </div>
      </section>
    );
  }

  if (activeModule.key === "kpis") {
    if (!kpis) return null;

    const cards = [
      {
        label: "Sales Orders",
        value: kpis.sales_order_count,
        sub:
          kpis.total_sales_amount !== undefined
            ? `Revenue: ${formatCurrency(kpis.total_sales_amount)}`
            : undefined,
        permitted: kpis.sales_order_count !== undefined,
        table: "sales_orders",
      },
      {
        label: "Purchase Orders",
        value: kpis.purchase_order_count,
        sub:
          kpis.total_purchase_amount !== undefined
            ? `Spend: ${formatCurrency(kpis.total_purchase_amount)}`
            : undefined,
        permitted: kpis.purchase_order_count !== undefined,
        table: "purchase_orders",
      },
      {
        label: "Inventory Records",
        value: kpis.inventory_records,
        sub:
          kpis.low_stock_count !== undefined
            ? `Low Stock Alerts: ${kpis.low_stock_count}`
            : undefined,
        permitted: kpis.inventory_records !== undefined,
        table: "inventory",
      },
      {
        label: "Active Vendors",
        value: kpis.vendor_count,
        permitted: kpis.vendor_count !== undefined,
        table: "vendors",
      },
      {
        label: "Catalog Products",
        value: kpis.product_count,
        permitted: kpis.product_count !== undefined,
        table: "products",
      },
    ];

    return (
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2>Overview KPIs</h2>
            <p className="muted">
              Tenant: <code>{kpis.tenant_id}</code> &middot; Role: <code>{role}</code>
            </p>
          </div>
        </div>

        <div className="kpi-grid">
          {cards.map((card) => (
            <div
              key={card.label}
              className={`kpi-card ${card.permitted ? "" : "kpi-restricted"}`}
            >
              <div className="kpi-label">{card.label}</div>
              {card.permitted ? (
                <>
                  <div className="kpi-value">{card.value}</div>
                  {card.sub && <div className="kpi-sub">{card.sub}</div>}
                </>
              ) : (
                <div className="kpi-locked-note">
                  &#128274; Omitted for <code>{role}</code> ({card.table})
                </div>
              )}
            </div>
          ))}
        </div>
      </section>
    );
  }

  const columns = rows.length > 0 ? Object.keys(rows[0]) : [];
  const strippedCostCols = (activeModule.maskedCostColumns || []).filter(
    (col) => rows.length > 0 && !columns.includes(col)
  );

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>{activeModule.label}</h2>
          <p className="muted">
            Endpoint: <code>GET {activeModule.endpoint}</code> &middot; {rows.length}{" "}
            row{rows.length === 1 ? "" : "s"}
          </p>
        </div>
      </div>

      {strippedCostCols.length > 0 && (
        <div className="masked-banner">
          &#128274; <strong>Column-Level RBAC Active:</strong> Sensitive cost column
          {strippedCostCols.length > 1 ? "s" : ""}{" "}
          {strippedCostCols.map((c) => (
            <code key={c}>{c}</code>
          ))}{" "}
          stripped server-side for role <code>{role}</code>.
        </div>
      )}

      {rows.length === 0 ? (
        <div className="empty-state">No records returned for this tenant.</div>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                {columns.map((col) => (
                  <th key={col}>{col}</th>
                ))}
                {strippedCostCols.map((col) => (
                  <th key={col} className="col-masked">
                    {col} &#128274;
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, idx) => (
                <tr key={String(row.id ?? idx)}>
                  {columns.map((col) => (
                    <td key={col}>{formatCell(row[col])}</td>
                  ))}
                  {strippedCostCols.map((col) => (
                    <td key={col} className="cell-masked">
                      &bull;&bull;&bull; (RBAC omitted)
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
};
