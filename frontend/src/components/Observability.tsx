import { useCallback, useEffect, useMemo, useState } from "react";

import { fetchMetricsText } from "../lib/api";
import { Icon } from "./Icon";

interface MetricsSnapshot {
  requests: number;
  orderSuccess: number;
  orderTotal: number;
  inventoryConflicts: number;
  outboxPending: number;
  outboxFailed: number;
  consumerFailures: number;
}

const emptyMetrics: MetricsSnapshot = {
  requests: 0,
  orderSuccess: 0,
  orderTotal: 0,
  inventoryConflicts: 0,
  outboxPending: 0,
  outboxFailed: 0,
  consumerFailures: 0
};

const alertRules = [
  ["API 不可达", "目标连续 1 分钟不可抓取"],
  ["5xx 比例", "5 分钟错误率超过 5%"],
  ["Outbox 积压", "超过 50 条且持续 5 分钟"],
  ["最老消息", "未发布超过 120 秒"],
  ["消费失败", "死信路径出现重试耗尽"]
];

export function Observability() {
  const [snapshot, setSnapshot] = useState<MetricsSnapshot>(emptyMetrics);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const text = await fetchMetricsText();
      setSnapshot(parseMetrics(text));
      setUpdatedAt(
        new Intl.DateTimeFormat("zh-CN", {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit"
        }).format(new Date())
      );
    } catch {
      setError("暂时无法读取 API 指标端点，请检查 Prometheus 和 API 是否已启动。");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const interval = window.setInterval(() => void load(), 15000);
    return () => window.clearInterval(interval);
  }, [load]);

  const successRate = useMemo(
    () => (snapshot.orderTotal > 0 ? (snapshot.orderSuccess / snapshot.orderTotal) * 100 : 0),
    [snapshot.orderSuccess, snapshot.orderTotal]
  );

  return (
    <div className="commerce-page observability-page">
      <header className="module-header">
        <div>
          <p className="section-index">06 / TELEMETRY &amp; SIGNALS</p>
          <h1>可观测性</h1>
          <p>
            API、Celery Worker 与 Outbox Relay 分别暴露 Prometheus 指标。
            请求 ID 和 W3C Trace ID 会从 HTTP 入口传播到异步消费者日志。
          </p>
        </div>
        <button className="text-button" onClick={() => void load()} type="button">
          <Icon name="refresh" />
          刷新 · {updatedAt || "读取中"}
        </button>
      </header>

      {error ? (
        <div className="module-alert error" role="alert">
          {error}
        </div>
      ) : null}

      <section className="observability-metrics" aria-label="实时指标快照">
        <MetricCard
          detail="API 累计计数"
          label="HTTP 请求"
          loading={loading}
          value={snapshot.requests.toLocaleString("zh-CN")}
        />
        <MetricCard
          detail={`${snapshot.orderSuccess} / ${snapshot.orderTotal} 成功或幂等重放`}
          label="订单成功率"
          loading={loading}
          value={`${successRate.toFixed(1)}%`}
        />
        <MetricCard
          detail="PostgreSQL 原子预占拒绝"
          label="库存冲突"
          loading={loading}
          value={snapshot.inventoryConflicts.toLocaleString("zh-CN")}
        />
        <MetricCard
          attention={snapshot.outboxPending + snapshot.outboxFailed > 0}
          detail={`待发布 ${snapshot.outboxPending} · 待重试 ${snapshot.outboxFailed}`}
          label="Outbox 积压"
          loading={loading}
          value={(snapshot.outboxPending + snapshot.outboxFailed).toLocaleString("zh-CN")}
        />
        <MetricCard
          attention={snapshot.consumerFailures > 0}
          detail="消费异常尝试累计"
          label="消费失败"
          loading={loading}
          value={snapshot.consumerFailures.toLocaleString("zh-CN")}
        />
      </section>

      <div className="observability-grid">
        <section className="observability-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-count">LINKS</span>
              <h2>观测工作台</h2>
            </div>
            <span className="subtle-label">LOCAL STACK</span>
          </div>
          <div className="observability-link-list">
            <a href="http://localhost:3000/d/holdledger-overview" target="_blank" rel="noreferrer">
              <span>GRAFANA</span>
              <strong>交易可靠性仪表盘</strong>
              <small>请求、订单、库存冲突、Outbox 与消费者</small>
              <Icon name="arrow" />
            </a>
            <a href="http://localhost:9090/alerts" target="_blank" rel="noreferrer">
              <span>PROMETHEUS</span>
              <strong>指标、查询与告警状态</strong>
              <small>5 秒抓取 API、Worker 和 Relay</small>
              <Icon name="arrow" />
            </a>
            <a href="/metrics" target="_blank" rel="noreferrer">
              <span>RAW</span>
              <strong>API 指标原文</strong>
              <small>Prometheus exposition format</small>
              <Icon name="arrow" />
            </a>
          </div>
        </section>

        <section className="observability-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-count">ALERTS</span>
              <h2>可靠性规则</h2>
            </div>
            <span className="subtle-label">PROMETHEUS RULES</span>
          </div>
          <div className="alert-rule-list">
            {alertRules.map(([title, detail], index) => (
              <div key={title}>
                <span>{String(index + 1).padStart(2, "0")}</span>
                <strong>{title}</strong>
                <small>{detail}</small>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="trace-explainer">
        <div>
          <p className="section-index">REQUEST → OUTBOX → CONSUMER</p>
          <h2>一条 Trace，贯穿同步与异步。</h2>
        </div>
        <p>
          HTTP 入口提取或生成 Trace ID，写入审计和 Outbox 事件。Relay 发布消息时继续携带，
          Celery 消费任务在结构化 JSON 日志中恢复同一上下文，便于跨进程定位问题。
        </p>
      </section>
    </div>
  );
}

function MetricCard({
  label,
  value,
  detail,
  loading,
  attention = false
}: {
  label: string;
  value: string;
  detail: string;
  loading: boolean;
  attention?: boolean;
}) {
  return (
    <article className={attention ? "attention" : ""}>
      <small>{label}</small>
      <strong>{loading ? "…" : value}</strong>
      <span>{detail}</span>
    </article>
  );
}

function parseMetrics(text: string): MetricsSnapshot {
  const total = (metric: string, labels?: (line: string) => boolean) =>
    text
      .split("\n")
      .filter(
        (line) =>
          (line.startsWith(`${metric}{`) || line.startsWith(`${metric} `)) &&
          (!labels || labels(line))
      )
      .reduce((sum, line) => sum + Number(line.split(" ").at(-1) || 0), 0);

  return {
    requests: total("holdledger_http_requests_total"),
    orderSuccess: total(
      "holdledger_order_outcomes_total",
      (line) => line.includes('outcome="created"') || line.includes('outcome="replayed"')
    ),
    orderTotal: total("holdledger_order_outcomes_total"),
    inventoryConflicts: total("holdledger_inventory_conflicts_total"),
    outboxPending: total(
      "holdledger_outbox_events",
      (line) => line.includes('status="PENDING"') || line.includes('status="PROCESSING"')
    ),
    outboxFailed: total(
      "holdledger_outbox_events",
      (line) => line.includes('status="FAILED"')
    ),
    consumerFailures: total("holdledger_consumer_failures_total")
  };
}
