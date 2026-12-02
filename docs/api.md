# HoldLedger API

OpenAPI is available at `/docs` and `/openapi.json`.

## Public health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health/live` | Process liveness |
| GET | `/health/ready` | PostgreSQL, Redis and RabbitMQ readiness |
| GET | `/api/v1/system/info` | Current build and stage |
| GET | `/metrics` | Prometheus exposition for the API process |

## Authentication

| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/auth/login` | Body: tenant slug, email and password |
| POST | `/api/v1/auth/refresh` | Uses HttpOnly refresh Cookie and rotates it |
| POST | `/api/v1/auth/logout` | Revokes current refresh session and clears Cookie |
| GET | `/api/v1/auth/me` | Requires access bearer token |

Login response:

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "expires_at": "2026-11-30T06:00:00Z",
  "user": {
    "email": "admin@example.com",
    "tenant_slug": "demo",
    "role": "TENANT_ADMIN",
    "permissions": ["tenant.read", "membership.manage"]
  }
}
```

The refresh token is deliberately absent from the JSON body.

## Tenant administration

| Method | Path | Required permission |
|---|---|---|
| GET | `/api/v1/admin/organizations` | `organization.read` |
| POST | `/api/v1/admin/organizations` | `organization.manage` |
| GET | `/api/v1/admin/memberships` | `membership.read` |
| POST | `/api/v1/admin/memberships` | `membership.manage` |
| GET | `/api/v1/admin/audit-logs` | `audit.read` |

## Catalog and orders

| Method | Path | Required permission |
|---|---|---|
| GET | `/api/v1/catalog` | `catalog.read` |
| POST | `/api/v1/admin/venues` | `catalog.manage` |
| POST | `/api/v1/admin/events` | `catalog.manage` |
| POST | `/api/v1/admin/sessions` | `catalog.manage` |
| POST | `/api/v1/admin/ticket-types` | `catalog.manage` |
| POST | `/api/v1/orders` | `order.create` + `Idempotency-Key` |
| GET | `/api/v1/orders` | `order.read` |
| GET | `/api/v1/orders/{id}` | `order.read` |
| POST | `/api/v1/orders/{id}/cancel` | `order.cancel` |

Order creation reserves inventory in PostgreSQL. Replaying the same key and request body returns
the original order with `Idempotency-Replayed: true`.

## Payments

| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/webhooks/payments/{provider}` | Public HMAC-signed webhook |
| POST | `/api/v1/dev/orders/{id}/pay` | Local-only signed simulator |
| POST | `/api/v1/dev/maintenance/expire-orders` | Local-only manual expiry trigger |

Webhook headers:

```text
X-Payment-Timestamp: <unix-seconds>
X-Payment-Signature: <hex-hmac-sha256>
```

The signature input is:

```text
timestamp + "." + raw_request_body
```

Callback results:

- `PROCESSED`: order changed from pending payment to paid.
- `DUPLICATE`: the same event was already processed or the order was already paid.
- `REJECTED`: signed event was persisted but violated amount, currency or order state rules.

List endpoints support `limit` and `offset`. Current list responses include `items`, `total`,
`limit` and `offset`.

## Refunds and reliable messaging

| Method | Path | Required permission | Notes |
|---|---|---|---|
| POST | `/api/v1/orders/{id}/refund` | `order.refund` | Requires `Idempotency-Key`; one full refund per paid order |
| GET | `/api/v1/admin/refunds` | `notification.read` | Paginated refund state |
| GET | `/api/v1/admin/notifications` | `notification.read` | Local delivery records produced by consumers |
| GET | `/api/v1/admin/outbox-events` | `outbox.read` | Outbox status, attempts and last error |
| POST | `/api/v1/dev/outbox/fail-test` | `outbox.read` | Local-only retry/DLQ fault exercise |

Refund request:

```json
{
  "reason": "Schedule conflict"
}
```

The refund mutation writes `PAID → REFUNDING`, the idempotency record, audit row and
`REFUND_REQUESTED` Outbox event in one transaction. The consumer advances
`REFUNDING → REFUNDED` and emits `REFUND_COMPLETED`.

Outbox and consumer mechanics are documented in [reliability.md](reliability.md).

## Error format

```json
{
  "error": {
    "code": "FORBIDDEN",
    "message": "Your role does not allow this operation",
    "details": {
      "required_permission": "organization.manage"
    }
  },
  "request_id": "...",
  "trace_id": "..."
}
```

