import type { NavigationItem, NavigationId, Principal } from "../types";
import { Icon } from "./Icon";

interface SidebarProps {
  active: NavigationId;
  items: NavigationItem[];
  onNavigate: (id: NavigationId) => void;
  user: Principal;
  onLogout: () => void;
}

const roleLabels = {
  TENANT_ADMIN: "租户管理员",
  OPERATOR: "运营人员",
  SUPPORT: "支持人员",
  VIEWER: "只读成员"
};

export function Sidebar({ active, items, onNavigate, user, onLogout }: SidebarProps) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <div>
          <strong>HoldLedger</strong>
          <small>EVENT COMMERCE</small>
        </div>
      </div>

      <div className="workspace-chip">
        <span className="workspace-avatar">HL</span>
        <span>
          <small>当前工作区</small>
          <strong>{user.tenant_name}</strong>
        </span>
      </div>

      <nav aria-label="主导航">
        <p className="nav-label">运营台</p>
        {items.map((item) => (
          <button
            className={active === item.id ? "nav-item active" : "nav-item"}
            key={item.id}
            onClick={() => onNavigate(item.id)}
            type="button"
          >
            <Icon name={item.icon} />
            <span>{item.label}</span>
            {!item.available && <em>阶段 {item.stage}</em>}
          </button>
        ))}
      </nav>

      <div className="sidebar-foot">
        <span className="user-avatar">
          {user.display_name.slice(0, 1).toUpperCase()}
        </span>
        <div className="user-summary">
          <strong>{user.display_name}</strong>
          <small>{roleLabels[user.role]}</small>
        </div>
        <button className="logout-button" type="button" onClick={onLogout}>
          退出
        </button>
      </div>
    </aside>
  );
}

