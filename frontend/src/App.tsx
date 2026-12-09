import React, { useCallback, useEffect, useState } from "react";
import {
  fetchKpis,
  fetchMe,
  fetchTableEndpoint,
  login,
  queryCopilot,
  toApiErrorPayload,
} from "./api";
import { CopilotPanel } from "./components/CopilotPanel";
import { DashboardContent } from "./components/DashboardContent";
import { LoginBar } from "./components/LoginBar";
import { ModuleTabs } from "./components/ModuleTabs";
import {
  MODULE_TABS,
  type AIQueryResponse,
  type ApiErrorPayload,
  type KpisResponse,
  type ModuleConfig,
  type ModuleKey,
  type UserInfo,
} from "./types";

const DEMO_PASSWORD = "Password123!";

export const App: React.FC = () => {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserInfo | null>(null);
  const [allowedTables, setAllowedTables] = useState<string[]>([]);
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [activeTabKey, setActiveTabKey] = useState<ModuleKey>("kpis");
  const [kpis, setKpis] = useState<KpisResponse | null>(null);
  const [rows, setRows] = useState<Record<string, unknown>[]>([]);
  const [dataLoading, setDataLoading] = useState(false);
  const [dataError, setDataError] = useState<ApiErrorPayload | null>(null);

  const [probing403, setProbing403] = useState(false);
  const [forbiddenProbeResult, setForbiddenProbeResult] =
    useState<ApiErrorPayload | null>(null);

  const [copilotLoading, setCopilotLoading] = useState(false);
  const [copilotResponse, setCopilotResponse] =
    useState<AIQueryResponse | null>(null);
  const [copilotError, setCopilotError] = useState<ApiErrorPayload | null>(null);

  const activeModule: ModuleConfig =
    MODULE_TABS.find((t) => t.key === activeTabKey) || MODULE_TABS[0];

  const isTabLocked =
    activeModule.table !== null && !allowedTables.includes(activeModule.table);

  const authenticate = useCallback(async (email: string, password: string) => {
    setAuthLoading(true);
    setAuthError(null);
    try {
      const loginRes = await login(email, password);
      const meRes = await fetchMe(loginRes.access_token);
      setToken(loginRes.access_token);
      setUser(meRes.user);
      setAllowedTables(meRes.allowed_tables);
      setActiveTabKey("kpis");
      setForbiddenProbeResult(null);
      setCopilotResponse(null);
      setCopilotError(null);
    } catch (err) {
      const payload = toApiErrorPayload(err);
      setAuthError(`Login failed (HTTP ${payload.status}): ${payload.detail}`);
    } finally {
      setAuthLoading(false);
    }
  }, []);

  const handleLogout = () => {
    setToken(null);
    setUser(null);
    setAllowedTables([]);
    setKpis(null);
    setRows([]);
    setDataError(null);
    setForbiddenProbeResult(null);
    setCopilotResponse(null);
    setCopilotError(null);
  };

  useEffect(() => {
    if (!token || !user) return;
    if (isTabLocked) {
      setDataLoading(false);
      setDataError(null);
      return;
    }

    let cancelled = false;
    const load = async () => {
      setDataLoading(true);
      setDataError(null);
      try {
        if (activeModule.key === "kpis") {
          const data = await fetchKpis(token);
          if (!cancelled) setKpis(data);
        } else {
          const data = await fetchTableEndpoint(activeModule.endpoint, token);
          if (!cancelled) setRows(data.items);
        }
      } catch (err) {
        if (!cancelled) setDataError(toApiErrorPayload(err));
      } finally {
        if (!cancelled) setDataLoading(false);
      }
    };

    load();
    return () => {
      cancelled = true;
    };
  }, [token, user, activeModule, isTabLocked]);

  const handleSelectTab = (tab: ModuleConfig) => {
    setActiveTabKey(tab.key);
    setForbiddenProbeResult(null);
  };

  const handleTestBackend403 = async () => {
    if (!token) return;
    setProbing403(true);
    setForbiddenProbeResult(null);
    try {
      await fetchTableEndpoint(activeModule.endpoint, token);
    } catch (err) {
      setForbiddenProbeResult(toApiErrorPayload(err));
    } finally {
      setProbing403(false);
    }
  };

  const handleAskCopilot = async (question: string) => {
    if (!token) return;
    setCopilotLoading(true);
    setCopilotError(null);
    try {
      const res = await queryCopilot(question, token);
      setCopilotResponse(res);
    } catch (err) {
      setCopilotError(toApiErrorPayload(err));
      setCopilotResponse(null);
    } finally {
      setCopilotLoading(false);
    }
  };

  return (
    <div className="app-shell">
      <LoginBar
        user={user}
        allowedTables={allowedTables}
        loading={authLoading}
        error={authError}
        onQuickLogin={(email) => authenticate(email, DEMO_PASSWORD)}
        onManualLogin={authenticate}
        onLogout={handleLogout}
      />

      {user ? (
        <main className="workspace-grid">
          <div className="main-column">
            <ModuleTabs
              activeTab={activeTabKey}
              allowedTables={allowedTables}
              role={user.role}
              onSelectTab={handleSelectTab}
            />
            <DashboardContent
              activeModule={activeModule}
              isLocked={isTabLocked}
              role={user.role}
              tenantId={user.tenant_id}
              kpis={kpis}
              rows={rows}
              loading={dataLoading}
              error={dataError}
              forbiddenProbeResult={forbiddenProbeResult}
              probing403={probing403}
              onTestBackend403={handleTestBackend403}
            />
          </div>

          <CopilotPanel
            isAuthenticated={Boolean(token)}
            tenantId={user.tenant_id}
            role={user.role}
            loading={copilotLoading}
            response={copilotResponse}
            error={copilotError}
            onAsk={handleAskCopilot}
          />
        </main>
      ) : (
        <main className="unauth-hero">
          <div className="unauth-card">
            <h2>Select a Demo Account Above</h2>
            <p className="muted">
              Click any of the 8 seeded accounts in the top bar (Acme Industrial or Globex
              Corp) to inspect role-based module locking, server-side column masking, and
              the tenant-isolated AI Copilot.
            </p>
          </div>
        </main>
      )}
    </div>
  );
};

export default App;
