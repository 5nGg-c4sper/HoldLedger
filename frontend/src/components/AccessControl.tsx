import { useEffect, useState, type FormEvent } from "react";

import {
  ApiError,
  createMembership,
  createOrganization,
  fetchMemberships,
  fetchOrganizations
} from "../lib/api";
import type {
  Membership,
  MembershipRole,
  Organization,
  Principal
} from "../types";
import { Icon } from "./Icon";

const roleLabels: Record<MembershipRole, string> = {
  TENANT_ADMIN: "租户管理员",
  OPERATOR: "运营人员",
  SUPPORT: "支持人员",
  VIEWER: "只读成员"
};

interface AccessControlProps {
  user: Principal;
}

export function AccessControl({ user }: AccessControlProps) {
  const canReadMembers = user.permissions.includes("membership.read");
  const canManageMembers = user.permissions.includes("membership.manage");
  const canReadOrganizations = user.permissions.includes("organization.read");
  const canManageOrganizations = user.permissions.includes("organization.manage");
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!canReadMembers && !canReadOrganizations) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    const requests: Promise<unknown>[] = [];
    if (canReadOrganizations) {
      requests.push(
        fetchOrganizations().then((items) => {
          if (!cancelled) setOrganizations(items);
        })
      );
    }
    if (canReadMembers) {
      requests.push(
        fetchMemberships().then((page) => {
          if (!cancelled) setMemberships(page.items);
        })
      );
    }

    void Promise.all(requests)
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof ApiError ? cause.message : "访问数据加载失败。");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [canReadMembers, canReadOrganizations]);

  if (!canReadMembers && !canReadOrganizations) {
    return (
      <PermissionDenied
        message="当前角色没有查看租户成员或组织信息的权限。"
        title="访问受限"
      />
    );
  }

  return (
    <div className="access-page">
      <header className="module-header">
        <div>
          <p className="section-index">02 / IDENTITY & TENANCY</p>
          <h1>访问与成员</h1>
          <p>
            成员角色决定 API 权限；数据库 RLS 独立执行租户边界。角色与租户上下文
            始终由服务端解析。
          </p>
        </div>
        <div className="tenant-stamp">
          <small>ACTIVE TENANT</small>
          <strong>{user.tenant_name}</strong>
          <span>{user.tenant_slug}</span>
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

      <div className="access-grid">
        <section className="access-panel organization-panel" aria-labelledby="org-heading">
          <div className="panel-heading">
            <div>
              <span className="panel-count">{organizations.length.toString().padStart(2, "0")}</span>
              <h2 id="org-heading">组织</h2>
            </div>
            <span className="subtle-label">TENANT SCOPED</span>
          </div>

          <div className="organization-list">
            {loading ? (
              <div className="list-skeleton">正在读取组织…</div>
            ) : organizations.length ? (
              organizations.map((organization) => (
                <div className="organization-row" key={organization.id}>
                  <span>{organization.name.slice(0, 2).toUpperCase()}</span>
                  <div>
                    <strong>{organization.name}</strong>
                    <small>/{organization.slug}</small>
                  </div>
                  <em>{organization.status === "ACTIVE" ? "启用" : "停用"}</em>
                </div>
              ))
            ) : (
              <div className="list-empty">租户内尚无组织。</div>
            )}
          </div>

          {canManageOrganizations ? (
            <OrganizationForm
              onCreated={(organization) => {
                setOrganizations((current) => [...current, organization]);
                setNotice(`组织 ${organization.name} 已创建。`);
                setError("");
              }}
            />
          ) : null}
        </section>

        <section className="access-panel member-panel" aria-labelledby="member-heading">
          <div className="panel-heading">
            <div>
              <span className="panel-count">{memberships.length.toString().padStart(2, "0")}</span>
              <h2 id="member-heading">成员</h2>
            </div>
            <span className="subtle-label">RBAC</span>
          </div>

          <div className="member-table-wrap">
            <table className="member-table">
              <thead>
                <tr>
                  <th>成员</th>
                  <th>角色</th>
                  <th>组织</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                {memberships.map((membership) => (
                  <tr key={membership.id}>
                    <td>
                      <span className="member-avatar">
                        {membership.display_name.slice(0, 1).toUpperCase()}
                      </span>
                      <span>
                        <strong>{membership.display_name}</strong>
                        <small>{membership.email}</small>
                      </span>
                    </td>
                    <td>
                      <span className={`role-chip ${membership.role.toLowerCase()}`}>
                        {roleLabels[membership.role]}
                      </span>
                    </td>
                    <td>{membership.organization_name ?? "租户级"}</td>
                    <td>
                      <span className="member-status">{membership.status}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!loading && memberships.length === 0 ? (
              <div className="list-empty">租户内尚无成员。</div>
            ) : null}
          </div>

          {canManageMembers ? (
            <MembershipForm
              organizations={organizations}
              onCreated={(membership) => {
                setMemberships((current) => [...current, membership]);
                setNotice(`成员 ${membership.display_name} 已加入租户。`);
                setError("");
              }}
            />
          ) : null}
        </section>
      </div>
    </div>
  );
}

function OrganizationForm({ onCreated }: { onCreated: (item: Organization) => void }) {
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      onCreated(await createOrganization({ name, slug }));
      setName("");
      setSlug("");
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "组织创建失败。");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="compact-form" onSubmit={submit}>
      <p>新建组织</p>
      <div>
        <input
          aria-label="组织名称"
          disabled={submitting}
          onChange={(event) => setName(event.target.value)}
          placeholder="例如 上海运营中心"
          required
          value={name}
        />
        <input
          aria-label="组织 slug"
          disabled={submitting}
          onChange={(event) => setSlug(event.target.value.toLowerCase())}
          pattern="[a-z0-9-]+"
          placeholder="shanghai"
          required
          value={slug}
        />
        <button disabled={submitting} type="submit">
          {submitting ? "创建中" : "创建"}
          <Icon name="arrow" />
        </button>
      </div>
      {error ? <small className="inline-error">{error}</small> : null}
    </form>
  );
}

function MembershipForm({
  organizations,
  onCreated
}: {
  organizations: Organization[];
  onCreated: (item: Membership) => void;
}) {
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState<MembershipRole>("VIEWER");
  const [organizationId, setOrganizationId] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      onCreated(
        await createMembership({
          email,
          display_name: displayName,
          role,
          organization_id: organizationId || null,
          initial_password: password || null
        })
      );
      setEmail("");
      setDisplayName("");
      setPassword("");
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "成员创建失败。");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="membership-form" onSubmit={submit}>
      <p>添加租户成员</p>
      <div className="membership-form-grid">
        <label>
          姓名
          <input
            disabled={submitting}
            onChange={(event) => setDisplayName(event.target.value)}
            required
            value={displayName}
          />
        </label>
        <label>
          邮箱
          <input
            disabled={submitting}
            onChange={(event) => setEmail(event.target.value)}
            required
            type="email"
            value={email}
          />
        </label>
        <label>
          角色
          <select
            disabled={submitting}
            onChange={(event) => setRole(event.target.value as MembershipRole)}
            value={role}
          >
            {Object.entries(roleLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          组织
          <select
            disabled={submitting}
            onChange={(event) => setOrganizationId(event.target.value)}
            value={organizationId}
          >
            <option value="">租户级</option>
            {organizations.map((organization) => (
              <option key={organization.id} value={organization.id}>
                {organization.name}
              </option>
            ))}
          </select>
        </label>
        <label className="wide-field">
          新用户初始密码
          <input
            autoComplete="new-password"
            disabled={submitting}
            minLength={12}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="已有用户可留空"
            type="password"
            value={password}
          />
        </label>
      </div>
      {error ? <small className="inline-error">{error}</small> : null}
      <button className="primary-button" disabled={submitting} type="submit">
        {submitting ? "正在添加…" : "添加成员"}
        <Icon name="arrow" />
      </button>
    </form>
  );
}

function PermissionDenied({ title, message }: { title: string; message: string }) {
  return (
    <div className="permission-denied">
      <span>403</span>
      <h1>{title}</h1>
      <p>{message}</p>
    </div>
  );
}

