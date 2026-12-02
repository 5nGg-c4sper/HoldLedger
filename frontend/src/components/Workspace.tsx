import { useCallback, useEffect, useState } from "react";

import { fetchReadiness } from "../lib/api";
import type {
  DependencyHealth,
  HealthState,
  NavigationId,
  NavigationItem,
  Principal,
  ReadinessResponse
} from "../types";
import { AccessControl } from "./AccessControl";
import { AuditLog } from "./AuditLog";
import { CatalogPage } from "./CatalogPage";
import { InventoryPage } from "./InventoryPage";
import { OrderCenter } from "./OrderCenter";
import { Observability } from "./Observability";
import { PaymentCenter } from "./PaymentCenter";
import { Overview } from "./Overview";
import { PlannedModule } from "./PlannedModule";
import { ReliabilityCenter } from "./ReliabilityCenter";
import { Sidebar } from "./Sidebar";

const navigation: NavigationItem[] = [
  {
    id: "overview",
    label: "运行概览",
    shortLabel: "概览",
    stage: 1,
    available: true,
    icon: "overview"
  },
  {
    id: "access",
    label: "访问与成员",
    shortLabel: "访问",
    stage: 2,
    available: true,
    icon: "access"
  },
  {
    id: "audit",
    label: "操作审计",
    shortLabel: "审计",
    stage: 2,
    available: true,
    icon: "audit"
  },
  {
    id: "catalog",
    label: "场馆与活动",
    shortLabel: "活动",
    stage: 3,
    available: true,
    icon: "venue"
  },
  {
    id: "inventory",
    label: "票种与库存",
    shortLabel: "库存",
    stage: 3,
    available: true,
    icon: "inventory"
  },
  {
    id: "orders",
    label: "订单中心",
    shortLabel: "订单",
    stage: 3,
    available: true,
    icon: "order"
  },
  {
    id: "payments",
    label: "支付与退款",
    shortLabel: "支付",
    stage: 4,
    available: true,
    icon: "payment"
  },
  {
    id: "notifications",
    label: "通知投递",
    shortLabel: "通知",
    stage: 5,
    available: true,
    icon: "bell"
  },
  {
    id: "observability",
    label: "可观测性",
    shortLabel: "监控",
    stage: 6,
    available: true,
    icon: "metrics"
  }
];

export function Workspace({ user, onLogout }: { user: Principal; onLogout: () => void }) {
  const [active, setActive] = useState<NavigationId>("overview");
  const [healthState, setHealthState] = useState<HealthState>("checking");
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [lastChecked, setLastChecked] = useState("");

  const refreshHealth = useCallback(async () => {
    setHealthState("checking");
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 5000);

    try {
      const report = await fetchReadiness(controller.signal);
      setReadiness(report);
      setHealthState(report.status === "ready" ? "up" : "down");
    } catch {
      setReadiness(null);
      setHealthState("down");
    } finally {
      window.clearTimeout(timeout);
      setLastChecked(
        new Intl.DateTimeFormat("zh-CN", {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit"
        }).format(new Date())
      );
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
    const interval = window.setInterval(() => void refreshHealth(), 30000);
    return () => window.clearInterval(interval);
  }, [refreshHealth]);

  const checks: Record<string, DependencyHealth> = readiness?.checks ?? {};
  const activeItem = navigation.find((item) => item.id === active) ?? navigation[0];

  return (
    <div className="app-shell">
      <Sidebar
        active={active}
        items={navigation}
        onLogout={onLogout}
        onNavigate={setActive}
        user={user}
      />
      <main className="main-area">
        <header className="topbar">
          <div className="mobile-brand">
            <span>HL</span>
            <strong>HoldLedger</strong>
          </div>
          <div>
            <p>版本 1.0 · 完整交易与发布验收</p>
            <strong>{activeItem.label}</strong>
          </div>
          <div className="topbar-actions">
            <span className={`top-status ${healthState}`}>
              <i />
              {healthState === "checking"
                ? "检查环境"
                : healthState === "up"
                  ? "环境就绪"
                  : "环境未就绪"}
            </span>
            <span className="topbar-user">{user.display_name}</span>
            <a href="/docs" rel="noreferrer" target="_blank">
              API Docs
            </a>
          </div>
        </header>

        <nav className="mobile-nav" aria-label="移动端导航">
          {navigation.map((item) => (
            <button
              className={item.id === active ? "active" : ""}
              key={item.id}
              onClick={() => setActive(item.id)}
              type="button"
            >
              {item.shortLabel}
            </button>
          ))}
        </nav>

        {active === "overview" ? (
          <Overview
            checks={checks}
            healthState={healthState}
            lastChecked={lastChecked}
            onRefresh={() => void refreshHealth()}
          />
        ) : null}
        {active === "access" ? <AccessControl user={user} /> : null}
        {active === "audit" ? <AuditLog user={user} /> : null}
        {active === "catalog" ? <CatalogPage user={user} /> : null}
        {active === "inventory" ? <InventoryPage user={user} /> : null}
        {active === "orders" ? <OrderCenter user={user} /> : null}
        {active === "payments" ? <PaymentCenter user={user} /> : null}
        {active === "notifications" ? <ReliabilityCenter user={user} /> : null}
        {active === "observability" ? <Observability /> : null}
        {active !== "overview" &&
        active !== "access" &&
        active !== "audit" &&
        active !== "catalog" &&
        active !== "inventory" &&
        active !== "orders" &&
        active !== "payments" &&
        active !== "notifications" &&
        active !== "observability" ? (
          <PlannedModule item={activeItem} onBack={() => setActive("overview")} />
        ) : null}
      </main>
    </div>
  );
}

