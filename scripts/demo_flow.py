#!/usr/bin/env python3
"""Run an end-to-end local transaction through the real HoldLedger API."""

import json
import os
import secrets
import time
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API_URL = os.getenv("HOLDLEDGER_DEMO_API_URL", "http://localhost:8000").rstrip("/")
TENANT_SLUG = os.getenv("HOLDLEDGER_BOOTSTRAP_TENANT_SLUG", "demo")
ADMIN_EMAIL = os.getenv("HOLDLEDGER_BOOTSTRAP_ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.getenv(
    "HOLDLEDGER_BOOTSTRAP_ADMIN_PASSWORD",
    "ChangeMe-Local-123!",
)


def api(
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    trace_id: str | None = None,
) -> Any:
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    if trace_id is not None:
        headers["traceparent"] = f"00-{trace_id}-{secrets.token_hex(8)}-01"

    request = Request(
        f"{API_URL}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
        method=method,
    )
    try:
        with urlopen(request, timeout=15) as response:
            content = response.read()
            return json.loads(content) if content else None
    except HTTPError as exc:
        payload = exc.read().decode(errors="replace")
        raise RuntimeError(f"{method} {path} failed with {exc.code}: {payload}") from exc


def wait_for_refund(token: str, order_id: str, refund_id: str, trace_id: str) -> dict[str, Any]:
    for _ in range(30):
        refunds = api(
            "GET",
            "/api/v1/admin/refunds?limit=100",
            token=token,
            trace_id=trace_id,
        )
        refund = next((item for item in refunds["items"] if item["id"] == refund_id), None)
        order = api(
            "GET",
            f"/api/v1/orders/{order_id}",
            token=token,
            trace_id=trace_id,
        )
        if refund is not None and order["status"] == "REFUNDED":
            return refund
        time.sleep(0.5)
    raise TimeoutError("Refund did not complete within 15 seconds")


def wait_for_messaging(
    token: str,
    order_id: str,
    refund_id: str,
    trace_id: str,
) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    for _ in range(30):
        notifications = api(
            "GET",
            "/api/v1/admin/notifications?limit=100",
            token=token,
            trace_id=trace_id,
        )
        outbox = api(
            "GET",
            "/api/v1/admin/outbox-events?limit=100",
            token=token,
            trace_id=trace_id,
        )
        order_notifications = [
            {
                "kind": item["kind"],
                "status": item["status"],
            }
            for item in notifications["items"]
            if item["order_id"] == order_id
        ]
        order_events = [
            {
                "event_type": item["event_type"],
                "status": item["status"],
                "attempts": item["attempts"],
            }
            for item in outbox["items"]
            if item["aggregate_id"] in {order_id, refund_id}
        ]
        refund_notified = any(
            item["kind"] == "REFUND_COMPLETED" and item["status"] == "SENT"
            for item in order_notifications
        )
        refund_event_published = any(
            item["event_type"] == "REFUND_COMPLETED" and item["status"] == "PUBLISHED"
            for item in order_events
        )
        if refund_notified and refund_event_published:
            return order_notifications, order_events
        time.sleep(0.5)
    raise TimeoutError("Refund notification or Outbox publication did not complete")


def main() -> None:
    trace_id = secrets.token_hex(16)
    login = api(
        "POST",
        "/api/v1/auth/login",
        body={
            "tenant_slug": TENANT_SLUG,
            "email": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD,
        },
        trace_id=trace_id,
    )
    token = login["access_token"]
    catalog = api("GET", "/api/v1/catalog", token=token, trace_id=trace_id)
    ticket = next(
        ticket
        for session in catalog["sessions"]
        for ticket in session["ticket_types"]
        if ticket["available_qty"] > 0
    )
    suffix = secrets.token_hex(6)
    order = api(
        "POST",
        "/api/v1/orders",
        token=token,
        idempotency_key=f"demo-order-{suffix}",
        trace_id=trace_id,
        body={"items": [{"ticket_type_id": ticket["id"], "quantity": 1}]},
    )
    payment = api(
        "POST",
        f"/api/v1/dev/orders/{order['id']}/pay",
        token=token,
        trace_id=trace_id,
    )
    refund = api(
        "POST",
        f"/api/v1/orders/{order['id']}/refund",
        token=token,
        idempotency_key=f"demo-refund-{suffix}",
        trace_id=trace_id,
        body={"reason": "HoldLedger end-to-end demo"},
    )
    final_refund = wait_for_refund(token, order["id"], refund["id"], trace_id)
    order_notifications, order_events = wait_for_messaging(
        token,
        order["id"],
        refund["id"],
        trace_id,
    )
    print(
        json.dumps(
            {
                "trace_id": trace_id,
                "order": {
                    "order_no": order["order_no"],
                    "status": "REFUNDED",
                },
                "payment": {"status": payment["status"]},
                "refund": {
                    "id": final_refund["id"],
                    "status": final_refund["status"],
                },
                "notifications": order_notifications,
                "outbox": order_events,
                "management_url": "http://localhost:8080",
                "grafana_url": "http://localhost:3000/d/holdledger-overview",
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
