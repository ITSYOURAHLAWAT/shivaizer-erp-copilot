import React, { useState } from "react";
import { DEMO_ACCOUNTS, type UserInfo } from "../types";

interface LoginBarProps {
  user: UserInfo | null;
  allowedTables: string[];
  loading: boolean;
  error: string | null;
  onQuickLogin: (email: string) => void;
  onManualLogin: (email: string, password: string) => void;
  onLogout: () => void;
}

export const LoginBar: React.FC<LoginBarProps> = ({
  user,
  allowedTables,
  loading,
  error,
  onQuickLogin,
  onManualLogin,
  onLogout,
}) => {
  const [showManual, setShowManual] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("Password123!");

  const acmeAccounts = DEMO_ACCOUNTS.filter((a) => a.tenantId === "acme");
  const globexAccounts = DEMO_ACCOUNTS.filter((a) => a.tenantId === "globex");

  const handleManualSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password) return;
    onManualLogin(email.trim(), password);
  };

  return (
    <header className="login-bar">
      <div className="login-bar-top">
        <div className="brand">
          <span className="brand-mark">S</span>
          <div>
            <h1>Shivaizer ERP AI Copilot</h1>
            <p className="brand-sub">Multi-Tenant RBAC &amp; SQL-Guarded Copilot</p>
          </div>
        </div>

        <div className="jwt-status">
          {user ? (
            <div className="jwt-badge">
              <span className={`tenant-pill tenant-${user.tenant_id}`}>
                tenant_id: <strong>{user.tenant_id}</strong>
              </span>
              <span className="role-pill">
                role: <strong>{user.role}</strong>
              </span>
              <span className="tables-pill" title={allowedTables.join(", ")}>
                allowed_tables: <strong>{allowedTables.length}</strong> (
                {allowedTables.join(", ")})
              </span>
              <button
                type="button"
                className="btn-ghost btn-sm"
                onClick={onLogout}
                disabled={loading}
              >
                Sign out
              </button>
            </div>
          ) : (
            <div className="jwt-badge jwt-empty">
              <span>Not authenticated — select a demo account or sign in</span>
            </div>
          )}
        </div>
      </div>

      <div className="quick-switch-row">
        <div className="tenant-group">
          <span className="tenant-group-label acme-label">Acme Industrial</span>
          <div className="account-buttons">
            {acmeAccounts.map((acc) => {
              const isActive = user?.email === acc.email;
              return (
                <button
                  key={acc.email}
                  type="button"
                  className={`btn-account ${isActive ? "active" : ""}`}
                  onClick={() => onQuickLogin(acc.email)}
                  disabled={loading}
                  title={`${acc.email} (${acc.role})`}
                >
                  <span className="acc-role">{acc.label}</span>
                  <span className="acc-email">{acc.email}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="tenant-group">
          <span className="tenant-group-label globex-label">Globex Corp</span>
          <div className="account-buttons">
            {globexAccounts.map((acc) => {
              const isActive = user?.email === acc.email;
              return (
                <button
                  key={acc.email}
                  type="button"
                  className={`btn-account ${isActive ? "active" : ""}`}
                  onClick={() => onQuickLogin(acc.email)}
                  disabled={loading}
                  title={`${acc.email} (${acc.role})`}
                >
                  <span className="acc-role">{acc.label}</span>
                  <span className="acc-email">{acc.email}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="manual-toggle-wrap">
          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={() => setShowManual((v) => !v)}
          >
            {showManual ? "Hide Manual Login" : "Manual Login"}
          </button>
        </div>
      </div>

      {showManual && (
        <form className="manual-login-form" onSubmit={handleManualSubmit}>
          <input
            type="email"
            placeholder="Email (e.g. admin@acme.com)"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
          <input
            type="password"
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          <button type="submit" className="btn-primary btn-sm" disabled={loading}>
            {loading ? "Signing in..." : "Sign In"}
          </button>
        </form>
      )}

      {error && <div className="banner-error">{error}</div>}
    </header>
  );
};
