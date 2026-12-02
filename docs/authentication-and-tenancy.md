# Authentication and Tenancy

## Token model

Access tokens are HS256 JWTs with a 15-minute default lifetime. They contain:

- subject user ID
- tenant ID
- refresh-session ID
- membership version
- issuer, audience, issued-at and expiry

Access tokens are returned in JSON and retained only in browser memory. Refresh tokens are
HS256 JWTs delivered in an `HttpOnly`, `SameSite=Lax` cookie scoped to `/api/v1/auth`.

Only SHA-256 refresh-token digests are stored in PostgreSQL. Each successful refresh
revokes the current session row and creates a replacement in the same token family. A
second use of an already rotated token revokes every active token in that family.

## Tenant context

1. Login resolves the active tenant slug from the global tenant directory.
2. The following identity query opens a transaction and calls
   `set_config('app.tenant_id', :tenant_id, true)`.
3. PostgreSQL RLS applies the matching `tenant_id` policy.
4. The authenticated API dependency verifies the refresh session, user, membership status
   and membership version on every protected request.
5. Role permissions are derived from the current database membership, not from a role claim
   embedded in the access token.

Tenant IDs are never accepted from request bodies or arbitrary request headers. Background
work added in later stages must set the tenant context explicitly per tenant.

## Row-level security

The following tables enable and force RLS:

- `organizations`
- `memberships`
- `refresh_sessions`
- `audit_logs`

The migration also uses tenant-composite foreign keys for memberships and refresh sessions.
This provides defense in depth: application code must set a tenant context, while PostgreSQL
also rejects writes that disagree with the active tenant.

The API intentionally does not connect as PostgreSQL's database owner. The Compose startup
provisions a separate `holdledger_app` role with `NOSUPERUSER` and `NOBYPASSRLS`. Migrations
and role provisioning use the owner connection; API, workers and seed operations use the
restricted application URL. This prevents PostgreSQL superuser bypass from silently
disabling the RLS defense.

## Password storage

Passwords use PBKDF2-HMAC-SHA256 with a random 16-byte salt and 600,000 iterations. Hash
records contain the algorithm and iteration count so future upgrades can verify and rehash
old records safely. Passwords and raw passwords never enter logs or audit records.

## Audit behavior

Authentication, logout, refresh rotation, organization creation and membership creation
append audit events with actor, tenant, request ID and trace ID. A PostgreSQL trigger rejects
updates and deletes on `audit_logs`.

Login failures for an existing identity record only a generic reason and never expose
whether the email or password was wrong.

