import http from "k6/http";
import { check } from "k6";
import { Counter } from "k6/metrics";

const BASE_URL = __ENV.BASE_URL || "http://api:8000";
const VUS = Number(__ENV.VUS || "100");
const LIMITED_STOCK = Number(__ENV.LIMITED_STOCK || "12");

http.setResponseCallback(http.expectedStatuses(200, 201, 409));

const ordersCreated = new Counter("orders_created");
const inventoryConflicts = new Counter("inventory_conflicts");
const unexpectedResponses = new Counter("unexpected_order_responses");

export const options = {
  scenarios: {
    contention: {
      executor: "per-vu-iterations",
      vus: VUS,
      iterations: 1,
      maxDuration: "30s"
    }
  },
  thresholds: {
    checks: ["rate==1"],
    http_req_failed: ["rate==0"],
    "http_req_duration{expected_response:true}": ["p(95)<3000"]
  }
};

export function setup() {
  const runId = `${Date.now()}-${Math.floor(Math.random() * 1_000_000)}`;
  const session = login();
  const organizations = request("GET", "/api/v1/admin/organizations", null, session);
  if (!Array.isArray(organizations) || organizations.length === 0) {
    throw new Error("No organization is available for load test setup");
  }
  const organizationId = organizations[0].id;
  const venue = request(
    "POST",
    "/api/v1/admin/venues",
    {
      organization_id: organizationId,
      name: `Load Test Hall ${runId}`,
      timezone: "UTC",
      capacity: 200
    },
    session
  );
  const event = request(
    "POST",
    "/api/v1/admin/events",
    {
      organization_id: organizationId,
      venue_id: venue.id,
      title: `Contention Event ${runId}`,
      slug: `contention-${runId}`,
      description: "Real 100-VU inventory contention test",
      status: "PUBLISHED"
    },
    session
  );
  const now = Date.now();
  const startsAt = new Date(now + 7 * 24 * 60 * 60 * 1000).toISOString();
  const sessionRecord = request(
    "POST",
    "/api/v1/admin/sessions",
    {
      event_id: event.id,
      starts_at: startsAt,
      ends_at: new Date(now + 7 * 24 * 60 * 60 * 1000 + 2 * 60 * 60 * 1000).toISOString(),
      sales_start_at: new Date(now - 60 * 60 * 1000).toISOString(),
      sales_end_at: new Date(now + 6 * 24 * 60 * 60 * 1000).toISOString()
    },
    session
  );
  const ticket = request(
    "POST",
    "/api/v1/admin/ticket-types",
    {
      session_id: sessionRecord.id,
      name: "Limited Contention Ticket",
      price_minor: 8800,
      currency: "CNY",
      capacity: LIMITED_STOCK
    },
    session
  );

  return {
    token: session.token,
    runId,
    ticketId: ticket.id,
    ticketCapacity: ticket.capacity
  };
}

export default function (data) {
  const idempotencyKey = `contention-${data.runId}-${__VU}-${__ITER}`;
  const response = http.post(
    `${BASE_URL}/api/v1/orders`,
    JSON.stringify({
      items: [{ ticket_type_id: data.ticketId, quantity: 1 }]
    }),
    {
      headers: authHeaders(data.token, idempotencyKey)
    }
  );

  if (response.status === 201) {
    ordersCreated.add(1);
  } else if (response.status === 409) {
    let code = "";
    try {
      code = response.json("error.code") || "";
    } catch (_error) {
      code = "";
    }
    if (code === "INVENTORY_INSUFFICIENT") {
      inventoryConflicts.add(1);
    } else {
      unexpectedResponses.add(1);
    }
  } else {
    unexpectedResponses.add(1);
  }

  check(response, {
    "order accepted or inventory conflict": (result) =>
      result.status === 201 ||
      (result.status === 409 && result.json("error.code") === "INVENTORY_INSUFFICIENT")
  });
}

export function teardown(data) {
  const catalog = request("GET", "/api/v1/catalog", null, {
    token: data.token
  });
  const ticket = catalog.sessions
    .flatMap((session) => session.ticket_types)
    .find((candidate) => candidate.id === data.ticketId);
  if (!ticket) {
    throw new Error("Load-test ticket disappeared before final verification");
  }
  const result = {
    ticket_id: ticket.id,
    capacity: ticket.capacity,
    reserved_qty: ticket.reserved_qty,
    sold_qty: ticket.sold_qty,
    available_qty: ticket.available_qty
  };
  const valid = check(result, {
    "reserved quantity equals capacity": (value) => value.reserved_qty === value.capacity,
    "sold quantity remains zero": (value) => value.sold_qty === 0,
    "available quantity reaches zero": (value) => value.available_qty === 0,
    "reservation never exceeds capacity": (value) =>
      value.reserved_qty <= value.capacity
  });
  console.log(`LOAD_TEST_INVENTORY ${JSON.stringify(result)}`);
  if (!valid) {
    throw new Error(`Inventory invariant failed: ${JSON.stringify(result)}`);
  }
}

export function handleSummary(data) {
  const summary = {
    orders_created: metricCount(data, "orders_created"),
    inventory_conflicts: metricCount(data, "inventory_conflicts"),
    unexpected_responses: metricCount(data, "unexpected_order_responses"),
    checks_rate: data.metrics.checks?.values?.rate ?? null,
    http_request_failed_rate: data.metrics.http_req_failed?.values?.rate ?? null,
    http_p95_ms: data.metrics.http_req_duration?.values?.["p(95)"] ?? null,
    thresholds: Object.fromEntries(
      Object.entries(data.metrics)
        .filter(([, metric]) => metric.thresholds)
        .map(([name, metric]) => [name, metric.thresholds])
    )
  };
  return {
    stdout: `${JSON.stringify(summary, null, 2)}\n`,
    "/scripts/results/k6-contention-summary.json": JSON.stringify(summary, null, 2)
  };
}

function login() {
  const response = http.post(
    `${BASE_URL}/api/v1/auth/login`,
    JSON.stringify({
      tenant_slug: __ENV.TENANT_SLUG || "demo",
      email: __ENV.ADMIN_EMAIL || "admin@example.com",
      password: __ENV.ADMIN_PASSWORD || "ChangeMe-Local-123!"
    }),
    { headers: { "Content-Type": "application/json", Accept: "application/json" } }
  );
  if (response.status !== 200) {
    throw new Error(`Login failed with ${response.status}: ${response.body}`);
  }
  return { token: response.json("access_token") };
}

function request(method, path, body, session) {
  const response = http.request(method, `${BASE_URL}${path}`, body ? JSON.stringify(body) : null, {
    headers: authHeaders(session.token)
  });
  if (response.status < 200 || response.status >= 300) {
    throw new Error(`${method} ${path} failed with ${response.status}: ${response.body}`);
  }
  return response.json();
}

function authHeaders(token, idempotencyKey = null) {
  const headers = {
    Accept: "application/json",
    "Content-Type": "application/json",
    Authorization: `Bearer ${token}`
  };
  if (idempotencyKey) {
    headers["Idempotency-Key"] = idempotencyKey;
  }
  return headers;
}

function metricCount(data, name) {
  return data.metrics[name]?.values?.count ?? 0;
}
