# HoldLedger Documentation

## Start here

- [Project README](../README.md)
- [Architecture](architecture.md)
- [Domain and ER model](domain-model.md)
- [API reference](api.md)
- [Authentication and tenancy](authentication-and-tenancy.md)
- [Reliability and Outbox](reliability.md)
- [Observability](observability.md)
- [Testing and load testing](testing.md)
- [End-to-end demo](demo.md)
- [Release checklist](release-checklist.md)
- [Changelog](../CHANGELOG.md)

## Verification history

1. [Foundation and local environment](verification-stage-1.md)
2. [Authentication and tenant isolation](verification-stage-2.md)
3. [Catalog, inventory and orders](verification-stage-3.md)
4. [Payments and timeout release](verification-stage-4.md)
5. [Outbox, refunds and consumers](verification-stage-5.md)
6. [Metrics, logs, traces and alerts](verification-stage-6.md)
7. [Test matrix and 100-VU contention](verification-stage-7.md)
8. [Release documentation, CI and demo acceptance](verification-stage-8.md)
- [1.0.1 login proxy hotfix](verification-hotfix-1.0.1.md)

## Core guarantees

- PostgreSQL is the only inventory and commercial-state authority.
- Order reservation and Outbox intent commit atomically.
- Payment events and asynchronous consumers are idempotent.
- RabbitMQ delivery is at least once; consumer effects are exactly once at the database level.
- Tenant data is protected by forced PostgreSQL row-level security.
- Operational metrics, alerts and Trace IDs come from real runtime behavior.
