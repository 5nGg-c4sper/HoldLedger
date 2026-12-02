import { useCallback, useEffect, useState } from "react";

import { ApiError, fetchCatalog } from "../lib/api";
import type { Catalog, EventSession, Principal, TicketType } from "../types";
import { Icon } from "./Icon";

interface InventoryRow {
  session: EventSession;
  ticket: TicketType;
}

export function InventoryPage({ user }: { user: Principal }) {
  const canRead = user.permissions.includes("inventory.read");
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!canRead) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      setCatalog(await fetchCatalog());
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "库存加载失败。");
    } finally {
      setLoading(false);
    }
  }, [canRead]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!canRead) {
    return (
      <div className="permission-denied">
        <span>403</span>
        <h1>库存访问受限</h1>
        <p>当前角色没有读取库存的权限。</p>
      </div>
    );
  }

  const rows: InventoryRow[] =
    catalog?.sessions.flatMap((session) =>
      session.ticket_types.map((ticket) => ({ session, ticket }))
    ) ?? [];

  return (
    <div className="commerce-page">
      <header className="module-header">
        <div>
          <p className="section-index">03 / INVENTORY LEDGER</p>
          <h1>票种与库存</h1>
          <p>
            PostgreSQL 库存行是唯一账本。`reserved` 表示待支付预占，`sold` 表示已支付；数据库约束禁止二者之和超过容量。
          </p>
        </div>
        <button className="text-button" onClick={() => void load()} type="button">
          <Icon name="refresh" />
          刷新账本
        </button>
      </header>

      {error ? (
        <div className="module-alert error" role="alert">
          {error}
        </div>
      ) : null}

      <div className="inventory-ledger">
        <div className="inventory-head">
          <span>票种 / 场次</span>
          <span>容量</span>
          <span>已预占</span>
          <span>已售</span>
          <span>可售</span>
          <span>占用率</span>
        </div>
        {loading ? <div className="commerce-loading">正在读取库存账本…</div> : null}
        {rows.map(({ session, ticket }) => {
          const occupied = ticket.reserved_qty + ticket.sold_qty;
          const ratio = ticket.capacity > 0 ? Math.round((occupied / ticket.capacity) * 100) : 0;
          return (
            <div className="inventory-row" key={ticket.id}>
              <span>
                <strong>{ticket.name}</strong>
                <small>
                  {session.event_title} · {session.venue_name}
                </small>
              </span>
              <span>{ticket.capacity}</span>
              <span className="reserved-value">{ticket.reserved_qty}</span>
              <span>{ticket.sold_qty}</span>
              <strong>{ticket.available_qty}</strong>
              <span className="inventory-meter">
                <i style={{ width: `${ratio}%` }} />
                <small>{ratio}%</small>
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

