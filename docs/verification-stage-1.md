# Stage 1 Verification

Verified on 2026-11-30 in `/Users/mmmz/HoldLedger`.

## Automated checks

| Check | Command | Result |
|---|---|---|
| Python lint | `uv run ruff check .` | Passed |
| Python formatting | `uv run ruff format --check .` | Passed |
| Backend tests | `uv run pytest -q` | 8 passed |
| Python target | `uv run python --version` | CPython 3.12.16 |
| TypeScript | `pnpm typecheck` | Passed |
| Frontend production build | `pnpm build` | Passed |
| Alembic SQL generation | `uv run alembic upgrade head --sql` | Passed |
| Compose configuration | official Docker Compose CLI `config --quiet` | Passed |

The frontend build produced a 234.50 kB JavaScript bundle and a 15.32 kB CSS bundle before
gzip. The main JavaScript bundle is 73.93 kB after gzip.

## Runtime smoke checks

- `GET /health/live` returned `200` and the stable service/version payload.
- `GET /api/v1/system/info` returned the stage 1 build identity.
- `GET /openapi.json` exposed `/health/live`, `/health/ready` and `/api/v1/system/info`.
- `GET /health/ready` returned `503` with actual PostgreSQL, Redis and RabbitMQ
  `connection_failed` states while those containers were not running.
- A supplied `X-Request-ID` was returned unchanged.
- A valid W3C `traceparent` trace ID was returned in `X-Trace-ID`.
- An unknown path returned the unified error envelope with request and trace IDs.
- Celery loaded with late acknowledgement and prefetch multiplier `1`.

## Browser checks

The React application was opened in the Codex in-app browser against the local Vite server.

- Desktop viewport: `1440 x 1000`.
- Mobile viewport: `390 x 844`.
- Desktop rail, health strip, transaction visual and foundation rows were checked.
- Mobile navigation switched from the rail to a horizontal strip with no page-level
  horizontal overflow.
- Selecting a planned module displayed its actual future stage and the return action worked
  on both desktop and mobile.
- Browser console warning/error query returned an empty list.
- The visible dependency states reflected the live API probe rather than fake data.

## Environment limitation

This host does not have Docker Desktop, OrbStack or another Docker-compatible daemon. The
Compose file is syntactically and semantically valid according to the official Compose CLI,
but `docker compose up --build` could not be executed here. PostgreSQL, Redis and RabbitMQ
integration checks remain part of the next environment-backed verification and are not
reported as passed.

