# Stage 8 Verification

Verified on 2026-12-02 in `/Users/mmmz/Documents/Codex/HoldLedger`.

## Release identity

```text
Version: 1.0.0
Implemented stage: 8
Name: Release documentation, CI, demo automation and acceptance verification
```

## Continuous integration

`.github/workflows/ci.yml` contains four jobs:

| Job | Checks |
|---|---|
| Backend quality | Ruff, format, 31 non-integration tests |
| Dependency integration | Real PostgreSQL, Redis and RabbitMQ services, migrations, app role, seed, 6 tests |
| Frontend | Frozen pnpm install, TypeScript and Vite production build |
| Compose | Compose configuration and API/worker/relay/frontend image builds |

`.github/workflows/full-stack.yml` is a manual release acceptance workflow:

1. start the complete Compose stack with `--wait`;
2. verify `/health/ready`;
3. run the real 100-VU k6 contention test;
4. upload the k6 summary artifact;
5. capture logs on failure and always clean up volumes.

Both workflow YAML files were parsed and validated locally.
The local repository has no configured GitHub remote, so remote Actions execution is pending the
first push; the workflow commands and their local equivalents are implemented and verified.

## Demo verification

`uv run python scripts/demo_flow.py` completed after the v1.0.0 rebuild.

Observed result:

| Item | Observed |
|---|---|
| Order | `HL-20261202-544367B5B437` |
| Order status | `REFUNDED` |
| Payment callback | `PROCESSED` |
| Refund | `SUCCEEDED` |
| `ORDER_CREATED` notification | `SENT` |
| `ORDER_PAID` notification | `SENT` |
| `REFUND_COMPLETED` notification | `SENT` |
| Four related Outbox events | All `PUBLISHED` |
| Outbox attempts | 1 per event |
| Trace ID | `32257508dd9583436ce5f0aea24f149e` |

The demo waits for asynchronous notification and Outbox completion rather than reporting a
partially propagated transaction.

## Local quality gates

| Check | Result |
|---|---|
| Fast test suite | 31 passed |
| Real dependency integration suite | 6 passed |
| Ruff and formatting | Passed |
| Python compile checks | Passed |
| TypeScript | Passed |
| Vite production build | Passed |
| Compose v1.0 images | Built successfully |
| API readiness | PostgreSQL, Redis and RabbitMQ all up |
| Prometheus targets | API, Worker and Relay up |
| k6 | 12 orders, 88 conflicts, 0 oversell |

## Documentation

The documentation index is [docs/README.md](README.md). It links:

- architecture and runtime topology;
- ER model and order state machine;
- API, authentication and tenant isolation;
- Transactional Outbox and consumer guarantees;
- Prometheus, Grafana and trace propagation;
- unit/integration/load-test strategy;
- one-command demo;
- release checklist;
- stage 1–8 verification history.

## Release boundary

This is a local-demo system. It intentionally does not connect to a real payment
provider or accept card/bank data. Production deployment still requires secret rotation, HTTPS,
ingress restrictions for management/metrics endpoints, backup tests, retention policies and
capacity validation. The release checklist records those requirements.
