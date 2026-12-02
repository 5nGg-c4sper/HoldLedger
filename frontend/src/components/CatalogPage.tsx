import { useCallback, useEffect, useState } from "react";

import { ApiError, fetchCatalog } from "../lib/api";
import type { Catalog, Principal } from "../types";
import { Icon } from "./Icon";

export function CatalogPage({ user }: { user: Principal }) {
  const canRead = user.permissions.includes("catalog.read");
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
      setError(cause instanceof ApiError ? cause.message : "目录加载失败。");
    } finally {
      setLoading(false);
    }
  }, [canRead]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!canRead) {
    return <PermissionDenied />;
  }

  const ticketCount =
    catalog?.sessions.reduce((total, session) => total + session.ticket_types.length, 0) ?? 0;

  return (
    <div className="commerce-page">
      <header className="module-header">
        <div>
          <p className="section-index">03 / CATALOG</p>
          <h1>场馆与活动</h1>
          <p>
            场馆、活动、场次和票种全部属于当前租户。公开销售状态与时间窗口在创建订单时再次校验。
          </p>
        </div>
        <button className="text-button" onClick={() => void load()} type="button">
          <Icon name="refresh" />
          刷新目录
        </button>
      </header>

      {error ? (
        <div className="module-alert error" role="alert">
          {error}
        </div>
      ) : null}

      <div className="catalog-metrics">
        <Metric label="场馆" value={catalog?.venues.length ?? 0} />
        <Metric label="活动" value={catalog?.events.length ?? 0} />
        <Metric label="场次" value={catalog?.sessions.length ?? 0} />
        <Metric label="票种" value={ticketCount} />
      </div>

      {loading ? <div className="commerce-loading">正在读取票务目录…</div> : null}

      <div className="session-stack">
        {catalog?.sessions.map((session, index) => {
          const totalAvailable = session.ticket_types.reduce(
            (sum, ticket) => sum + ticket.available_qty,
            0
          );
          return (
            <article className="session-card" key={session.id}>
              <div className="session-index">{String(index + 1).padStart(2, "0")}</div>
              <div className="session-main">
                <div className="session-title-row">
                  <div>
                    <p>{session.venue_name}</p>
                    <h2>{session.event_title}</h2>
                  </div>
                  <span className="session-status">{session.status}</span>
                </div>
                <div className="session-facts">
                  <span>
                    <small>演出时间</small>
                    {formatDate(session.starts_at)}
                  </span>
                  <span>
                    <small>销售截止</small>
                    {formatDate(session.sales_end_at)}
                  </span>
                  <span>
                    <small>可售总量</small>
                    {totalAvailable} 张
                  </span>
                </div>
                <div className="ticket-type-grid">
                  {session.ticket_types.map((ticket) => (
                    <div className="ticket-type-card" key={ticket.id}>
                      <div>
                        <strong>{ticket.name}</strong>
                        <small>{ticket.status}</small>
                      </div>
                      <span>{formatMoney(ticket.price_minor, ticket.currency)}</span>
                      <em>{ticket.available_qty} 张可售</em>
                    </div>
                  ))}
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div className="catalog-metric">
      <small>{label}</small>
      <strong>{String(value).padStart(2, "0")}</strong>
    </div>
  );
}

function PermissionDenied() {
  return (
    <div className="permission-denied">
      <span>403</span>
      <h1>目录访问受限</h1>
      <p>当前角色没有读取票务目录的权限。</p>
    </div>
  );
}

export function formatMoney(minor: number, currency: string): string {
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency,
    maximumFractionDigits: 2
  }).format(minor / 100);
}

export function formatDate(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  }).format(new Date(value));
}

