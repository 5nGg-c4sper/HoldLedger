# Stage 2 Verification

Verified on 2026-11-30 in `/Users/mmmz/Documents/Codex/HoldLedger`.

## Automated checks

| Check | Result |
|---|---|
| `uv lock --check --offline` | Passed; 66 packages resolved |
| Ruff lint | Passed |
| Ruff format check | Passed |
| Pytest | 22 passed |
| TypeScript `tsc --noEmit` | Passed |
| Vite production build | Passed |
| Alembic SQL generation | Passed |
| Compose YAML/service graph parse | Passed |

The PostgreSQL integration test runs using the restricted `holdledger_app` role and verifies
that a cross-tenant organization insert is rejected by RLS.

The frontend production build produced:

```text
JavaScript: 250.41 kB, 78.20 kB gzip
CSS:         27.69 kB,  6.18 kB gzip
```

## Covered behavior

- Password hashes differ per salt and reject incorrect passwords.
- Access and refresh JWT types cannot be substituted.
- Modified token signatures are rejected.
- Login creates a refresh session while storing only its SHA-256 digest.
- Wrong passwords produce a generic error and an audit event.
- Refresh returns a new access and refresh token.
- Reuse detection maps to a rejected refresh response.
- Logout revokes the matching refresh session.
- Authenticated users can call `/auth/me`.
- Viewer roles receive `403 FORBIDDEN` for organization management.
- Refresh tokens are delivered through an HttpOnly `SameSite=Lax` cookie.
- Missing refresh cookies return a unified `401` response and clear the cookie.
- OpenAPI exposes authentication and tenant-administration routes under `/api/v1`.
- The migration emits tenant tables, forced RLS policies and the append-only audit trigger.
- The restricted application role has `NOSUPERUSER` and `NOBYPASSRLS`.
- Real API login, refresh rotation, member listing, audit listing, logout and revoked-session
  rejection all pass against Dockerized PostgreSQL.
- Chrome desktop and mobile interaction verifies login, overview, member and audit pages.

## Runtime verification

- Docker Compose built seven services successfully.
- PostgreSQL 16 migration and idempotent demo seed completed successfully.
- `/health/ready` returned `200` with PostgreSQL, Redis and RabbitMQ all `up`.
- The Docker environment was accessed through approved local Docker socket escalation.
- Playwright used the installed Google Chrome because the in-app Computer Use helper was
  unavailable. Desktop viewport was `1440 x 1000`; mobile viewport was `390 x 844`.
- Browser member table displayed the seeded admin, and audit table displayed real login,
  refresh, logout and failed-login events.
- The only browser console error is the expected anonymous `/auth/refresh` `401` before login.

