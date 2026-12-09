export interface UserInfo {
  sub: string;
  user_id: number;
  email: string;
  tenant_id: string;
  role: string;
  full_name: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: UserInfo;
}

export interface MeResponse {
  user: UserInfo;
  allowed_tables: string[];
}

export interface KpisResponse {
  tenant_id: string;
  sales_order_count?: number;
  total_sales_amount?: number;
  purchase_order_count?: number;
  total_purchase_amount?: number;
  inventory_records?: number;
  low_stock_count?: number;
  vendor_count?: number;
  product_count?: number;
}

export interface AIQueryResponse {
  answer: string;
  mode: string;
  tool_or_sql: string;
  rows: Record<string, unknown>[];
  row_count: number;
  audit_logged: boolean;
}

export interface ApiErrorPayload {
  status: number;
  detail: string;
}

export type ModuleKey =
  | "kpis"
  | "sales_orders"
  | "purchase_orders"
  | "vendors"
  | "inventory"
  | "products";

export interface ModuleConfig {
  key: ModuleKey;
  label: string;
  table: string | null;
  endpoint: string;
  maskedCostColumns?: string[];
}

export const MODULE_TABS: ModuleConfig[] = [
  { key: "kpis", label: "Overview KPIs", table: null, endpoint: "/api/kpis" },
  { key: "sales_orders", label: "Sales Orders", table: "sales_orders", endpoint: "/api/sales" },
  { key: "purchase_orders", label: "Purchase Orders", table: "purchase_orders", endpoint: "/api/purchases" },
  { key: "vendors", label: "Vendors", table: "vendors", endpoint: "/api/vendors" },
  {
    key: "inventory",
    label: "Inventory",
    table: "inventory",
    endpoint: "/api/inventory",
    maskedCostColumns: ["unit_cost"],
  },
  {
    key: "products",
    label: "Products",
    table: "products",
    endpoint: "/api/products",
    maskedCostColumns: ["cost_price"],
  },
];

export interface DemoAccount {
  email: string;
  label: string;
  role: string;
  tenantId: "acme" | "globex";
  tenantName: string;
}

export const DEMO_ACCOUNTS: DemoAccount[] = [
  { email: "admin@acme.com", label: "Admin", role: "admin", tenantId: "acme", tenantName: "Acme Industrial" },
  { email: "sales@acme.com", label: "Sales", role: "sales_manager", tenantId: "acme", tenantName: "Acme Industrial" },
  { email: "purchase@acme.com", label: "Purchase", role: "purchase_manager", tenantId: "acme", tenantName: "Acme Industrial" },
  { email: "inventory@acme.com", label: "Inventory", role: "inventory_viewer", tenantId: "acme", tenantName: "Acme Industrial" },
  { email: "admin@globex.com", label: "Admin", role: "admin", tenantId: "globex", tenantName: "Globex Corp" },
  { email: "sales@globex.com", label: "Sales", role: "sales_manager", tenantId: "globex", tenantName: "Globex Corp" },
  { email: "purchase@globex.com", label: "Purchase", role: "purchase_manager", tenantId: "globex", tenantName: "Globex Corp" },
  { email: "inventory@globex.com", label: "Inventory", role: "inventory_viewer", tenantId: "globex", tenantName: "Globex Corp" },
];
