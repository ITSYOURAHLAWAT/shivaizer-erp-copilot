import React from "react";
import { MODULE_TABS, type ModuleConfig, type ModuleKey } from "../types";

interface ModuleTabsProps {
  activeTab: ModuleKey;
  allowedTables: string[];
  role: string;
  onSelectTab: (tab: ModuleConfig) => void;
}

export const ModuleTabs: React.FC<ModuleTabsProps> = ({
  activeTab,
  allowedTables,
  role,
  onSelectTab,
}) => {
  return (
    <nav className="module-tabs" aria-label="ERP Modules">
      {MODULE_TABS.map((tab) => {
        const isLocked = tab.table !== null && !allowedTables.includes(tab.table);
        const isActive = activeTab === tab.key;
        return (
          <button
            key={tab.key}
            type="button"
            className={`module-tab ${isActive ? "active" : ""} ${isLocked ? "locked" : ""}`}
            onClick={() => onSelectTab(tab)}
            title={
              isLocked
                ? `Restricted for ${role} — click to inspect RBAC enforcement`
                : `Open ${tab.label}`
            }
          >
            <span className="tab-label">{tab.label}</span>
            {isLocked && (
              <span className="lock-badge">
                &#128274; Restricted for {role}
              </span>
            )}
          </button>
        );
      })}
    </nav>
  );
};
