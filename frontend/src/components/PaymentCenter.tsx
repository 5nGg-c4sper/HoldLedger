import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  expirePendingOrders,
  fetchOrders,
  requestRefund,
  simulatePayment
} from "../lib/api";
import type { Order, PaymentCallbackResult, Principal } from "../types";
import { formatDate, formatMoney } from "./CatalogPage";
import { Icon } from "./Icon";

const statusLabels = {
  PENDING_PAYMENT: "待支付",
  PAID: "已支付",
  CANCELLED: "已取消",
  REFUNDING: "退款中",
  REFUNDED: "已退款"
};

export function PaymentCenter({ user }: { user: Principal }) {
  const canRead = user.permissions.includes("order.read");
  const canPay = user.permissions.includes("order.pay");
  const canExpire = user.permissions.includes("order.cancel");
  const canRefund = user.permissions.includes("order.refund");
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [processingId, setProcessingId] = useState<string | null>(null);
  const [lastCallback, setLastCallback] = useState<PaymentCallbackResult | null>(null);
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
      setOrders((await fetchOrders()).items);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "支付订单加载失败。");
    } finally {
      setLoading(false);
    }
  }, [canRead]);

  useEffect(() => {
    void load();
  }, [load]);

  async function pay(order: Order) {
    setProcessingId(order.id);
    setError("");
    setNotice("");
    try {
      const callback = await simulatePayment(order.id);
      setLastCallback(callback);
      setNotice(
        callback.status === "PROCESSED"
          ? "签名支付回调已处理，订单转为已支付。"
          : `支付回调返回 ${callback.status}：${callback.reason}`
      );
      setOrders((await fetchOrders()).items);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "模拟支付失败。");
    } finally {
      setProcessingId(null);
    }
  }

  async function expire() {
    setError("");
    try {
      const result = await expirePendingOrders();
      setNotice(`超时扫描完成，释放了 ${result.expired_orders} 笔订单。`);
      setOrders((await fetchOrders()).items);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "超时扫描失败。");
    }
  }

  async function refund(order: Order) {
    setProcessingId(order.id);
    setError("");
    setNotice("");
    try {
      const record = await requestRefund(order.id, "Admin demo refund");
      setNotice(
        `退款 ${record.id.slice(0, 8)} 已登记（${record.status}），异步消费者将完成退款并发送通知。`
      );
      setOrders((await fetchOrders()).items);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "退款申请失败。");
    } finally {
      setProcessingId(null);
    }
  }

  if (!canRead) {
    return (
      <div className="permission-denied">
        <span>403</span>
        <h1>支付访问受限</h1>
        <p>当前角色没有读取支付订单的权限。</p>
      </div>
    );
  }

  return (
    <div className="commerce-page">
      <header className="module-header">
        <div>
          <p className="section-index">04 / SIGNED PAYMENT CALLBACK</p>
          <h1>支付与回调</h1>
          <p>
            模拟支付同样经过 HMAC 签名、时间窗口、金额币种和订单状态校验。重复回调只处理一次；超时订单由 Celery 自动释放。
          </p>
        </div>
        <div className="payment-head-actions">
          {canExpire ? (
            <button className="text-button" onClick={() => void expire()} type="button">
              <Icon name="refresh" />
              立即扫描超时
            </button>
          ) : null}
          <button className="text-button" onClick={() => void load()} type="button">
            <Icon name="refresh" />
            刷新订单
          </button>
        </div>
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

      <div className="payment-layout">
        <section className="payment-order-list">
          <div className="inventory-head payment-head">
            <span>订单</span>
            <span>金额</span>
            <span>状态</span>
            <span>截止时间</span>
            <span>操作</span>
          </div>
          {loading ? <div className="commerce-loading">正在读取支付订单…</div> : null}
          {orders.map((order) => (
            <div className="payment-order-row" key={order.id}>
              <span>
                <strong>{order.order_no}</strong>
                <small>
                  {order.items.map((item) => `${item.ticket_name} × ${item.quantity}`).join(" / ")}
                </small>
              </span>
              <strong>{formatMoney(order.total_minor, order.currency)}</strong>
              <span className={`order-status ${order.status.toLowerCase()}`}>
                {statusLabels[order.status]}
              </span>
              <time>{formatDate(order.expires_at)}</time>
              {canPay && order.status === "PENDING_PAYMENT" ? (
                <button
                  disabled={processingId === order.id}
                  onClick={() => void pay(order)}
                  type="button"
                >
                  {processingId === order.id ? "回调处理中" : "模拟支付"}
                </button>
              ) : canRefund && order.status === "PAID" ? (
                <button
                  disabled={processingId === order.id}
                  onClick={() => void refund(order)}
                  type="button"
                >
                  {processingId === order.id ? "登记退款中" : "申请退款"}
                </button>
              ) : (
                <span className="payment-no-action">—</span>
              )}
            </div>
          ))}
        </section>

        <aside className="callback-inspector">
          <p className="section-index">CALLBACK RESULT</p>
          <h2>{lastCallback?.status ?? "等待回调"}</h2>
          <dl>
            <div>
              <dt>订单状态</dt>
              <dd>{lastCallback?.order_status ?? "—"}</dd>
            </div>
            <div>
              <dt>处理结果</dt>
              <dd>{lastCallback?.reason ?? "尚未执行模拟支付"}</dd>
            </div>
            <div>
              <dt>签名长度</dt>
              <dd>{lastCallback?.signature?.length ?? 0} chars</dd>
            </div>
          </dl>
          <p>
            回调签名由服务端生成并立即验证。页面只显示签名长度，不展示密钥或个人支付信息。
          </p>
        </aside>
      </div>
    </div>
  );
}

