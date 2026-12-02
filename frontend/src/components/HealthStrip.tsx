import type { DependencyHealth, HealthState } from "../types";
import { Icon } from "./Icon";

const labels: Record<string, string> = {
  postgres: "PostgreSQL",
  redis: "Redis",
  rabbitmq: "RabbitMQ"
};

interface HealthStripProps {
  state: HealthState;
  checks: Record<string, DependencyHealth>;
  onRefresh: () => void;
}

export function HealthStrip({ state, checks, onRefresh }: HealthStripProps) {
  const allNames = ["postgres", "redis", "rabbitmq"];

  return (
    <section className="health-section" aria-labelledby="health-title">
      <div className="section-heading">
        <div>
          <p className="section-index">01 / RUNTIME</p>
          <h2 id="health-title">基础设施状态</h2>
        </div>
        <button className="text-button" type="button" onClick={onRefresh}>
          <Icon name="refresh" />
          重新检查
        </button>
      </div>

      <div className="health-strip">
        <div className="health-summary">
          <span className={`large-status ${state}`} />
          <div>
            <strong>
              {state === "checking" ? "正在检查连接" : state === "up" ? "所有依赖可用" : "存在未连接依赖"}
            </strong>
            <p>数据来自实时 `/health/ready` 探测，不使用演示数值。</p>
          </div>
        </div>
        <div className="health-items">
          {allNames.map((name) => {
            const check = checks[name];
            const itemState = check?.status ?? "down";
            return (
              <div className="health-item" key={name}>
                <span className={`status-light ${state === "checking" ? "checking" : itemState}`} />
                <span>
                  <strong>{labels[name]}</strong>
                  <small>
                    {state === "checking"
                      ? "检查中"
                      : check
                        ? `${check.latency_ms} ms`
                        : "无法到达 API"}
                  </small>
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}

