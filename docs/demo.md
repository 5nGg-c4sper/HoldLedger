# End-to-End Demo

## Start

```bash
cp .env.example .env
docker compose up --build
```

Wait until the API and dependency health checks are ready:

```bash
curl http://localhost:8000/health/ready
```

## Run the transaction flow

In another terminal:

```bash
make demo
```

The script uses the real API to:

1. log in to the `demo` tenant;
2. select an available ticket from the seeded catalog;
3. create an order with a unique Idempotency-Key;
4. submit a signed mock-payment callback;
5. request a full refund;
6. wait for the refund consumer to reach `SUCCEEDED`;
7. display the final order, refund, notifications and Outbox records.

The output includes a Trace ID that can be searched in API, Relay and Worker JSON logs.

## Open the management surfaces

| Surface | URL |
|---|---|
| Operations admin | http://localhost:8080 |
| API documentation | http://localhost:8000/docs |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000/d/holdledger-overview |
| RabbitMQ management | http://localhost:15672 |

Default local credentials:

```text
Tenant: demo
Email: admin@example.com
Password: ChangeMe-Local-123!
```

These credentials are for local development only.

## Smoke verification

```bash
curl http://localhost:8000/health/live
curl http://localhost:8000/health/ready
curl http://localhost:8000/api/v1/system/info
curl http://localhost:8000/metrics
```

Expected system version is `1.0.1` and implemented stage is `8`.

## Safety boundary

- No card number, bank account or real payment provider is used.
- Payment callbacks are generated and verified inside the local simulator.
- Refunds are simulated and persisted with idempotent consumer processing.
