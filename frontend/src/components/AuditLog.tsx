import { useCallback, useEffect, useState } from "react";

import { ApiError, fetchAuditLogs } from "../lib/api";
import type { AuditRecord, Principal } from "../types";
import { Icon } from "./Icon";

const actionLabels: Record<string, string> = {
  AUTH_LOGIN: "登录",
  AUTH_LOGOUT: "登出",
  AUTH_REFRESH: "刷新会话",
  AUTH_REFRESH_REUSE: "检测到凭证复用",
  ORGANIZATION_CREATE: "创建组织",
  MEMBERSHIP_CREATE: "添加成员",
  BOOTSTRAP_ADMIN_CREATE: "初始化管理员"
};

export function AuditLog({ user }: { user: Principal }) {
  const canRead = user.permissions.includes("audit.read");
  const [items, setItems] = useState<AuditRecord[]>([]);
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
      setItems((await fetchAuditLogs()).items);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "审计记录加载失败。");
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
        <h1>审计访问受限</h1>
        <p>当前角色没有读取租户审计记录的权限。</p>
      </div>
    );
  }

  return (
    <div className="audit-page">
      <header className="module-header">
        <div>
          <p className="section-index">02 / APPEND-ONLY AUDIT</p>
          <h1>操作审计</h1>
          <p>
            审计记录与业务操作同步写入，并携带请求 ID、Trace ID 和租户上下文。数据库触发器禁止更新或删除历史记录。
          </p>
        </div>
        <button className="text-button" onClick={() => void load()} type="button">
          <Icon name="refresh" />
          刷新记录
        </button>
      </header>

      {error ? (
        <div className="module-alert error" role="alert">
          {error}
        </div>
      ) : null}

      <div className="audit-list">
        <div className="audit-list-head">
          <span>动作</span>
          <span>操作者</span>
          <span>结果</span>
          <span>追踪</span>
          <span>时间</span>
        </div>
        {loading ? <div className="list-skeleton">正在读取审计记录…</div> : null}
        {!loading && items.length === 0 ? (
          <div className="list-empty">尚无可显示的审计记录。</div>
        ) : null}
        {items.map((item) => (
          <div className="audit-row" key={item.id}>
            <span>
              <strong>{actionLabels[item.action] ?? item.action}</strong>
              <small>
                {item.resource_type}
                {item.resource_id ? ` · ${item.resource_id.slice(0, 8)}` : ""}
              </small>
            </span>
            <span>{item.actor_email ?? "系统"}</span>
            <span>
              <em className={`audit-outcome ${item.outcome.toLowerCase()}`}>
                {item.outcome}
              </em>
            </span>
            <span className="trace-cell">
              {item.request_id ? item.request_id.slice(0, 13) : "—"}
            </span>
            <time dateTime={item.created_at}>
              {new Intl.DateTimeFormat("zh-CN", {
                month: "2-digit",
                day: "2-digit",
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit"
              }).format(new Date(item.created_at))}
            </time>
          </div>
        ))}
      </div>
    </div>
  );
}

