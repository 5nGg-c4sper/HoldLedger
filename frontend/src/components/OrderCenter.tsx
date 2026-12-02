import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import {
  ApiError,
  cancelOrder,
  createOrder,
  fetchCatalog,
  fetchOrders
} from "../lib/api";
import type { Catalog, Order, OrderStatus, Principal } from "../types";
import { formatDate, formatMoney } from "./CatalogPage";
import { Icon } from "./Icon";

const statusLabels: Record<OrderStatus, string> = {
  PENDING_PAYMENT: "待支付",
  PAID: "已支付",
  CANCELLED: "已取消",
  REFUNDING: "退款中",
  REFUNDED: "已退款"
};

export function OrderCenter({ user }: { user: Principal }) {
  const canRead = user.permissions.includes("order.read");
  const canCreate = user.permissions.includes("order.create");
  const canCancel = user.permissions.includes("order.cancel");
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [ticketTypeId, setTicketTypeId] = useState("");
  const [quantity, setQuantity] = useState(1);
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => crypto.randomUUID());
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!canRead) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [catalogResult, orderResult] = await Promise.all([
        fetchCatalog(),
        fetchOrders()
      ]);
      setCatalog(catalogResult);
      setOrders(orderResult.items);
      const firstAvailable = catalogResult.sessions
        .flatMap((session) => session.ticket_types)
        .find((ticket) => ticket.available_qty > 0);
      setTicketTypeId((current) => current || firstAvailable?.id || "");
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "订单数据加载失败。");
    } finally {
      setLoading(false);
    }
  }, [canRead]);

  useEffect(() => {
    void load();
  }, [load]);

  const tickets = useMemo(
    () =>
      catalog?.sessions.flatMap((session) =>
        session.ticket_types.map((ticket) => ({
          ticket,
          session,
          label: `${session.event_title} · ${ticket.name} · ${formatMoney(
            ticket.price_minor,
            ticket.currency
          )}`
        }))
      ) ?? [],
    [catalog]
  );
  const selected = tickets.find((item) => item.ticket.id === ticketTypeId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canCreate || !selected) {
      return;
    }
    setSubmitting(true);
    setNotice("");
    setError("");
    try {
      const result = await createOrder({
        idempotencyKey,
        items: [{ ticket_type_id: selected.ticket.id, quantity }]
      });
      setOrders((current) => {
        const without = current.filter((order) => order.id !== result.order.id);
        return [result.order, ...without];
      });
      setNotice(
        result.replayed
          ? `相同 Idempotency-Key 已复用订单 ${result.order.order_no}。`
          : `订单 ${result.order.order_no} 已创建并预占库存。`
      );
      setCatalog(await fetchCatalog());
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "订单创建失败。");
    } finally {
      setSubmitting(false);
    }
  }

  async function cancel(order: Order) {
    setError("");
    try {
      const updated = await cancelOrder(order.id);
      setOrders((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      setNotice(`订单 ${updated.order_no} 已取消，预占库存已释放。`);
      setCatalog(await fetchCatalog());
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "订单取消失败。");
    }
  }

  if (!canRead) {
    return (
      <div className="permission-denied">
        <span>403</span>
        <h1>订单访问受限</h1>
        <p>当前角色没有读取订单的权限。</p>
      </div>
    );
  }

  return (
    <div className="commerce-page">
      <header className="module-header">
        <div>
          <p className="section-index">03 / ORDER TRANSACTION</p>
          <h1>订单中心</h1>
          <p>
            下单请求在 PostgreSQL 事务内锁定库存行并完成预占。相同 Idempotency-Key
            重复提交会返回同一订单。
          </p>
        </div>
        <span className="tenant-stamp compact-stamp">
          <small>HOLD WINDOW</small>
          <strong>15 MIN</strong>
          <span>待支付预占</span>
        </span>
      </header>

      {error ? (
        <div className="module-alert error" role="alert">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="module-alert success" role="status">
          {notice}
        </div>
      ) : null}

      <div className="order-workspace">
        <section className="order-create-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-count">NEW</span>
              <h2>创建订单</h2>
            </div>
          </div>
          {canCreate ? (
            <form onSubmit={submit}>
              <label>
                票种
                <select
                  disabled={submitting || loading}
                  onChange={(event) => setTicketTypeId(event.target.value)}
                  value={ticketTypeId}
                >
                  {tickets.map(({ ticket, label }) => (
                    <option
                      disabled={ticket.available_qty === 0}
                      key={ticket.id}
                      value={ticket.id}
                    >
                      {label} · 余 {ticket.available_qty}
                    </option>
                  ))}
                </select>
              </label>
              <div className="order-form-pair">
                <label>
                  数量
                  <input
                    disabled={submitting}
                    max={Math.min(50, selected?.ticket.available_qty ?? 1)}
                    min={1}
                    onChange={(event) => setQuantity(Number(event.target.value))}
                    type="number"
                    value={quantity}
                  />
                </label>
                <label>
                  订单金额
                  <input
                    disabled
                    value={
                      selected
                        ? formatMoney(
                            selected.ticket.price_minor * quantity,
                            selected.ticket.currency
                          )
                        : "—"
                    }
                  />
                </label>
              </div>
              <label>
                Idempotency-Key
                <div className="idempotency-field">
                  <input
                    disabled={submitting}
                    onChange={(event) => setIdempotencyKey(event.target.value)}
                    value={idempotencyKey}
                  />
                  <button
                    onClick={() => setIdempotencyKey(crypto.randomUUID())}
                    type="button"
                  >
                    换 Key
                  </button>
                </div>
              </label>
              <button
                className="primary-button order-submit"
                disabled={submitting || !selected || selected.ticket.available_qty < quantity}
                type="submit"
              >
                {submitting ? "正在锁定库存…" : "创建并预占"}
                {!submitting && <Icon name="arrow" />}
              </button>
              <p className="form-note">
                保留同一个 Key 再次提交，可用于验证幂等重放；点击“换 Key”开始一笔新订单。
              </p>
            </form>
          ) : (
            <div className="list-empty">当前角色没有创建订单权限。</div>
          )}
        </section>

        <section className="order-list-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-count">{String(orders.length).padStart(2, "0")}</span>
              <h2>最近订单</h2>
            </div>
            <button className="text-button" onClick={() => void load()} type="button">
              <Icon name="refresh" />
              刷新
            </button>
          </div>
          <div className="order-list">
            {loading ? <div className="commerce-loading">正在读取订单…</div> : null}
            {!loading && orders.length === 0 ? (
              <div className="list-empty">还没有订单，先创建第一笔预占。</div>
            ) : null}
            {orders.map((order) => (
              <article className="order-row" key={order.id}>
                <div className="order-row-top">
                  <span>
                    <strong>{order.order_no}</strong>
                    <small>{formatDate(order.created_at)}</small>
                  </span>
                  <span className={`order-status ${order.status.toLowerCase()}`}>
                    {statusLabels[order.status]}
                  </span>
                </div>
                <div className="order-lines">
                  {order.items.map((item, index) => (
                    <div key={`${order.id}-${item.ticket_type_id}-${index}`}>
                      <span>
                        {item.ticket_name} × {item.quantity}
                      </span>
                      <small>{formatDate(item.session_starts_at)}</small>
                    </div>
                  ))}
                </div>
                <div className="order-row-foot">
                  <span>
                    合计 <strong>{formatMoney(order.total_minor, order.currency)}</strong>
                  </span>
                  <span>截止 {formatDate(order.expires_at)}</span>
                  {canCancel && order.status === "PENDING_PAYMENT" ? (
                    <button onClick={() => void cancel(order)} type="button">
                      取消订单
                    </button>
                  ) : null}
                </div>
              </article>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

