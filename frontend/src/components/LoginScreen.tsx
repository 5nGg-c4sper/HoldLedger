import { useState, type FormEvent } from "react";

import { ApiError } from "../lib/api";
import { Icon } from "./Icon";

interface LoginScreenProps {
  onLogin: (input: {
    tenant_slug: string;
    email: string;
    password: string;
  }) => Promise<void>;
}

export function LoginScreen({ onLogin }: LoginScreenProps) {
  const [tenantSlug, setTenantSlug] = useState("demo");
  const [email, setEmail] = useState("admin@example.com");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      await onLogin({
        tenant_slug: tenantSlug.trim().toLowerCase(),
        email: email.trim().toLowerCase(),
        password
      });
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.status === 401
            ? "租户、邮箱或密码不正确。"
            : cause.message
          : "暂时无法连接认证服务。"
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-brand-panel">
        <div className="login-brand">
          <div className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <div>
            <strong>HoldLedger</strong>
            <small>MULTI-TENANT EVENT COMMERCE</small>
          </div>
        </div>

        <div className="login-statement">
          <p className="section-index">IDENTITY / TENANT BOUNDARY</p>
          <h1>
            每一次访问，
            <br />
            都有明确的
            <br />
            租户边界。
          </h1>
          <p>
            交易、库存与运营数据只向通过身份、成员关系和租户上下文校验的用户开放。
          </p>
        </div>

        <div className="login-access-map" aria-label="安全边界示意">
          <div>
            <span>01</span>
            <strong>Access JWT</strong>
            <small>15 分钟，仅保存在内存</small>
          </div>
          <i />
          <div>
            <span>02</span>
            <strong>Rotating refresh</strong>
            <small>HttpOnly Cookie，每次使用轮换</small>
          </div>
          <i />
          <div>
            <span>03</span>
            <strong>Tenant RLS</strong>
            <small>PostgreSQL 强制执行隔离</small>
          </div>
        </div>
      </section>

      <section className="login-form-panel">
        <div className="login-form-wrap">
          <p className="section-index">SECURE WORKSPACE ACCESS</p>
          <h2>进入运营工作区</h2>
          <p className="login-helper">
            使用租户 slug 和成员账号登录。初始账号由本地 seed 命令创建。
          </p>

          <form onSubmit={handleSubmit}>
            <label>
              租户 slug
              <input
                autoComplete="organization"
                disabled={submitting}
                maxLength={64}
                onChange={(event) => setTenantSlug(event.target.value)}
                required
                value={tenantSlug}
              />
            </label>
            <label>
              邮箱
              <input
                autoComplete="username"
                disabled={submitting}
                onChange={(event) => setEmail(event.target.value)}
                required
                type="email"
                value={email}
              />
            </label>
            <label>
              密码
              <input
                autoComplete="current-password"
                disabled={submitting}
                minLength={8}
                onChange={(event) => setPassword(event.target.value)}
                required
                type="password"
                value={password}
              />
            </label>

            {error ? (
              <div className="form-error" role="alert">
                {error}
              </div>
            ) : null}

            <button className="primary-button login-submit" disabled={submitting} type="submit">
              {submitting ? "正在验证身份…" : "安全登录"}
              {!submitting && <Icon name="arrow" />}
            </button>
          </form>

          <div className="login-security-note">
            <span className="status-light up" />
            <p>
              访问令牌不会写入 localStorage；会话失效时会通过 HttpOnly 刷新凭证自动恢复。
            </p>
          </div>
        </div>
      </section>
    </main>
  );
}

