import { useCallback, useEffect, useMemo, useState } from "react";

import {
  ApiError,
  fetchNotifications,
  fetchOutboxEvents,
  fetchRefunds
} from "../lib/api";
import type {
  Notification,
  OutboxEvent,
  Principal,
  Refund
} from "../types";
import { formatDate, formatMoney } from "./CatalogPage";
import { Icon } from "./Icon";

const eventLabels: Record<string, string> = {
  ORDER_CREATED: "订单创建",
  ORDER_PAID: "支付完成",
  ORDER_CANCELLED: "订单取消",
  REFUND_REQUESTED: "退款受理",
  REFUND_COMPLETED: "退款完成",
  TEST_ALWAYS_FAIL: "故障演练"
};

const outboxStatusLabels: Record<OutboxEvent["status"], string> = {
  PENDING: "待发布",
  PROCESSING: "发布中",
  PUBLISHED: "已发布",
  FAILED: "待重试"
};

const refundStatusLabels: Record<Refund["status"], string> = {
  REQUESTED: "已受理",
  PROCESSING: "处理中",
  SUCCEEDED: "已完成",
  FAILED: "失败"
};

export function ReliabilityCenter({ user }: { user: Principal }) {
  const canReadNotifications = user.permissions.includes("notification.read");
  const canReadOutbox = user.permissions.includes("outbox.read");
  const canReadRefunds = user.permissions.includes("order.refund");
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [outboxEvents, setOutboxEvents] = useState<OutboxEvent[]>([]);
  const [refunds, setRefunds] = useState<Refund[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastLoaded, setLastLoaded] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [notificationPage, outboxPage, refundPage] = await Promise.all([
        canReadNotifications ? fetchNotifications() : Promise.resolve(null),
        canReadOutbox ? fetchOutboxEvents() : Promise.resolve(null),
        canReadRefunds ? fetchRefunds() : Promise.resolve(null)
      ]);
      setNotifications(notificationPage?.items ?? []);
      setOutboxEvents(outboxPage?.items ?? []);
      setRefunds(refundPage?.items ?? []);
      setLastLoaded(
        new Intl.DateTimeFormat("zh-CN", {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit"
        }).format(new Date())
      );
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "可靠性数据加载失败。");
    } finally {
      setLoading(false);
    }
  }, [canReadNotifications, canReadOutbox, canReadRefunds]);

  useEffect(() => {
    void load();
  }, [load]);

  const outboxStats = useMemo(() => {
    return outboxEvents.reduce(
      (result, event) => {
        result[event.status] += 1;
        return result;
      },
      { PENDING: 0, PROCESSING: 0, PUBLISHED: 0, FAILED: 0 }
    );
  }, [outboxEvents]);

  if (!canReadNotifications && !canReadOutbox) {
    return (
      <div className="permission-denied">
        <span>403</span>
        <h1>可靠性数据受限</h1>
        <p>当前角色没有读取通知或 Outbox 的权限。</p>
      </div>
    );
  }

  return (
    <div className="commerce-page reliability-page">
      <header className="module-header">
        <div>
          <p className="section-index">05 / TRANSACTIONAL OUTBOX</p>
          <h1>通知与消息</h1>
          <p>
            业务状态与 Outbox 事件在同一 PostgreSQL 事务提交，Relay 通过
            RabbitMQ 至少一次投递；消费者以消息 ID 去重，失败重试后进入死信队列。
          </p>
        </div>
        <button className="text-button" onClick={() => void load()} type="button">
          <Icon name="refresh" />
          刷新 · {lastLoaded || "正在读取"}
        </button>
      </header>

      {error ? (
        <div className="module-alert error" role="alert">
          {error}
        </div>
      ) : null}

      <section className="reliability-metrics" aria-label="可靠消息指标">
        <div>
          <small>事件总量</small>
          <strong>{outboxEvents.length}</strong>
          <span>最近 100 条</span>
        </div>
        <div>
          <small>已发布</small>
          <strong>{outboxStats.PUBLISHED}</strong>
          <span>DB → RabbitMQ</span>
        </div>
        <div>
          <small>待处理</small>
          <strong>{outboxStats.PENDING + outboxStats.PROCESSING}</strong>
          <span>Relay 队列</span>
        </div>
        <div className={outboxStats.FAILED > 0 ? "attention" : ""}>
          <small>待重试</small>
          <strong>{outboxStats.FAILED}</strong>
          <span>指数退避</span>
        </div>
        <div>
          <small>通知 / 退款</small>
          <strong>
            {notifications.length} / {refunds.length}
          </strong>
          <span>真实消费记录</span>
        </div>
      </section>

      <div className="reliability-grid">
        <section className="reliability-panel outbox-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-count">OUTBOX</span>
              <h2>事务消息账本</h2>
            </div>
            <span className="subtle-label">SKIP LOCKED RELAY</span>
          </div>
          <div className="reliability-table-wrap">
            <div className="reliability-table-head outbox-table-row">
              <span>事件</span>
              <span>聚合</span>
              <span>状态</span>
              <span>尝试</span>
              <span>时间</span>
            </div>
            {loading ? <div className="list-skeleton">正在同步消息账本…</div> : null}
            {!loading && outboxEvents.length === 0 ? (
              <div className="list-empty">尚无 Outbox 事件。</div>
            ) : null}
            {outboxEvents.map((event) => (
              <div className="reliability-table-row outbox-table-row" key={event.id}>
                <span>
                  <strong>{eventLabels[event.event_type] ?? event.event_type}</strong>
                  <small>{event.id.slice(0, 8)}</small>
                </span>
                <span>
                  <strong>{event.aggregate_type}</strong>
                  <small>{event.aggregate_id.slice(0, 8)}</small>
                </span>
                <span className={`reliability-status ${event.status.toLowerCase()}`}>
                  {outboxStatusLabels[event.status]}
                </span>
                <strong>{event.attempts}</strong>
                <time>{formatDate(event.published_at ?? event.created_at)}</time>
              </div>
            ))}
          </div>
        </section>

        <aside className="consumer-model">
          <p className="section-index">AT-LEAST-ONCE</p>
          <h2>重复消息，只产生一次结果。</h2>
          <ol>
            <li>
              <span>01</span>
              <p>业务事务同时写入订单状态与 Outbox。</p>
            </li>
            <li>
              <span>02</span>
              <p>Relay 抢占事件并发布 RabbitMQ，失败后指数退避。</p>
            </li>
            <li>
              <span>03</span>
              <p>消费者在结果事务中写入 processed_messages。</p>
            </li>
            <li>
              <span>04</span>
              <p>重试耗尽后进入 holdledger.dead 死信队列。</p>
            </li>
          </ol>
        </aside>
      </div>

      <div className="reliability-lower-grid">
        <section className="reliability-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-count">NOTIFY</span>
              <h2>通知投递</h2>
            </div>
            <span className="subtle-label">{notifications.length} RECORDS</span>
          </div>
          <div className="notification-feed">
            {!loading && notifications.length === 0 ? (
              <div className="list-empty">支付、取消或退款后会生成真实通知记录。</div>
            ) : null}
            {notifications.map((notification) => (
              <article key={notification.id}>
                <span className="notification-mark">{notification.kind.slice(0, 2)}</span>
                <div>
                  <p>
                    <strong>{notification.subject}</strong>
                    <time>{formatDate(notification.sent_at)}</time>
                  </p>
                  <small>
                    {notification.recipient_email} · {notification.order_no}
                  </small>
                  <span>{notification.body}</span>
                </div>
              </article>
            ))}
          </div>
        </section>

        <section className="reliability-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-count">REFUND</span>
              <h2>退款状态</h2>
            </div>
            <span className="subtle-label">FULL REFUND · V1</span>
          </div>
          <div className="refund-list">
            {!loading && refunds.length === 0 ? (
              <div className="list-empty">尚无退款申请。</div>
            ) : null}
            {refunds.map((refund) => (
              <div className="refund-row" key={refund.id}>
                <span>
                  <strong>{refund.order_no}</strong>
                  <small>{refund.reason || "未填写原因"}</small>
                </span>
                <strong>{formatMoney(refund.amount_minor, refund.currency)}</strong>
                <span className={`reliability-status ${refund.status.toLowerCase()}`}>
                  {refundStatusLabels[refund.status]}
                </span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
