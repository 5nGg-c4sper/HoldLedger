import type { DependencyHealth, HealthState } from "../types";
import { HealthStrip } from "./HealthStrip";
import { Icon } from "./Icon";
import { Lifecycle } from "./Lifecycle";

interface OverviewProps {
  healthState: HealthState;
  checks: Record<string, DependencyHealth>;
  lastChecked: string;
  onRefresh: () => void;
}

const foundations = [
  ["一键环境", "Docker Compose · 迁移 · Seed · 健康检查"],
  ["完整交易", "幂等下单 · 支付 · 退款 · 通知"],
  ["可靠交付", "Outbox · 重试 · DLQ · Prometheus/Grafana"],
  ["发布验收", "CI · 演示脚本 · 100 VU · 发布清单"]
];

export function Overview({ healthState, checks, lastChecked, onRefresh }: OverviewProps) {
  return (
    <div className="overview">
      <section className="intro">
        <div className="intro-copy">
          <p className="section-index">HOLDLEDGER / OPERATIONS</p>
          <h1>
            每一张票，
            <br />
            都有可核对的去向。
          </h1>
          <p className="intro-lede">
            场馆、场次、票种和库存都属于明确的租户。订单创建在 PostgreSQL
            事务中锁定库存行，幂等键保证重试不会重复预占。
          </p>
          <div className="intro-actions">
            <a className="primary-button" href="/docs" target="_blank" rel="noreferrer">
              <Icon name="book" />
              查看 API 文档
              <Icon name="arrow" />
            </a>
            <span>当前版本：1.0.1</span>
          </div>
        </div>

        <div className="ledger-visual" aria-label="交易链路示意">
          <div className="ledger-topline">
            <span>TRANSACTION PATH</span>
            <span>PAYMENT</span>
          </div>
          <div className="ledger-route">
            <div className="route-node source">
              <span>01</span>
              <strong>API</strong>
              <small>认证 · 幂等 · 签名</small>
            </div>
            <i />
            <div className="route-node">
              <span>02</span>
              <strong>PostgreSQL</strong>
              <small>订单 · 库存 · Webhook 事件</small>
            </div>
            <i />
            <div className="route-node">
              <span>03</span>
              <strong>RabbitMQ</strong>
              <small>Outbox Relay · 消费者 · 指标</small>
            </div>
          </div>
          <div className="ledger-foot">
            <span>可观测边界：指标 + 告警 + Trace 关联</span>
            <span className="route-dot" />
          </div>
        </div>
      </section>

      <HealthStrip state={healthState} checks={checks} onRefresh={onRefresh} />

      <section className="foundation-section" aria-labelledby="foundation-title">
        <div className="section-heading">
          <div>
            <p className="section-index">02 / FOUNDATION</p>
            <h2 id="foundation-title">v1.0.1 交付基线</h2>
          </div>
          <span className="checked-time">最近检查 {lastChecked || "尚未完成"}</span>
        </div>
        <div className="foundation-list">
          {foundations.map(([title, detail], index) => (
            <div className="foundation-row" key={title}>
              <span className="foundation-number">0{index + 1}</span>
              <strong>{title}</strong>
              <span>{detail}</span>
              <span className="complete-mark">已就绪</span>
            </div>
          ))}
        </div>
      </section>

      <Lifecycle />

      <section className="scope-note">
        <div>
          <p className="section-index">03 / SCOPE NOTE</p>
          <h2>先把地基做对。</h2>
        </div>
        <p>
          HoldLedger 1.0 已完成从租户身份、库存交易、支付退款、可靠消息到监控告警的完整闭环，
          并提供真实演示脚本、CI 和 100 VU 防超卖验收，不使用模拟并发数据。
        </p>
      </section>

      <footer>
        <span>HoldLedger v1.0.1</span>
        <span>Python 3.12 · FastAPI · React</span>
      </footer>
    </div>
  );
}

