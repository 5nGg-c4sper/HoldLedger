import type {
  AuditPage,
  AuthResponse,
  Catalog,
  Membership,
  MembershipPage,
  MembershipRole,
  NotificationPage,
  Organization,
  Order,
  OrderPage,
  OutboxPage,
  PaymentCallbackResult,
  Principal,
  ReadinessResponse,
  Refund,
  RefundPage
} from "../types";

let accessToken: string | null = null;
let refreshPromise: Promise<AuthResponse> | null = null;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export async function fetchReadiness(signal?: AbortSignal): Promise<ReadinessResponse> {
  const response = await fetch("/health/ready", {
    headers: { Accept: "application/json" },
    signal
  });

  if (!response.ok && response.status !== 503) {
    throw new Error(`Health request failed with status ${response.status}`);
  }

  return (await response.json()) as ReadinessResponse;
}

export async function login(input: {
  tenant_slug: string;
  email: string;
  password: string;
}): Promise<AuthResponse> {
  const result = await request<AuthResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(input)
  });
  accessToken = result.access_token;
  return result;
}

export async function refreshAuth(): Promise<AuthResponse> {
  if (!refreshPromise) {
    refreshPromise = request<AuthResponse>(
      "/api/v1/auth/refresh",
      { method: "POST" },
      false
    )
      .then((result) => {
        accessToken = result.access_token;
        return result;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

export async function logout(): Promise<void> {
  try {
    await request<void>("/api/v1/auth/logout", { method: "POST" }, false);
  } finally {
    accessToken = null;
  }
}

export async function fetchMe(): Promise<Principal> {
  return request<Principal>("/api/v1/auth/me");
}

export async function fetchOrganizations(): Promise<Organization[]> {
  return request<Organization[]>("/api/v1/admin/organizations");
}

export async function createOrganization(input: {
  name: string;
  slug: string;
}): Promise<Organization> {
  return request<Organization>("/api/v1/admin/organizations", {
    method: "POST",
    body: JSON.stringify(input)
  });
}

export async function fetchMemberships(): Promise<MembershipPage> {
  return request<MembershipPage>("/api/v1/admin/memberships?limit=100");
}

export async function createMembership(input: {
  email: string;
  display_name: string;
  role: MembershipRole;
  organization_id: string | null;
  initial_password: string | null;
}): Promise<Membership> {
  return request<Membership>("/api/v1/admin/memberships", {
    method: "POST",
    body: JSON.stringify(input)
  });
}

export async function fetchAuditLogs(): Promise<AuditPage> {
  return request<AuditPage>("/api/v1/admin/audit-logs?limit=50");
}

export async function fetchCatalog(): Promise<Catalog> {
  return request<Catalog>("/api/v1/catalog");
}

export async function fetchOrders(): Promise<OrderPage> {
  return request<OrderPage>("/api/v1/orders?limit=100");
}

export async function createOrder(input: {
  idempotencyKey: string;
  items: Array<{ ticket_type_id: string; quantity: number }>;
}): Promise<{ order: Order; replayed: boolean }> {
  const result = await requestWithResponse<Order>("/api/v1/orders", {
    method: "POST",
    headers: { "Idempotency-Key": input.idempotencyKey },
    body: JSON.stringify({ items: input.items })
  });
  return {
    order: result.data,
    replayed: result.response.headers.get("Idempotency-Replayed") === "true"
  };
}

export async function cancelOrder(orderId: string): Promise<Order> {
  return request<Order>(`/api/v1/orders/${orderId}/cancel`, {
    method: "POST"
  });
}

export async function simulatePayment(orderId: string): Promise<PaymentCallbackResult> {
  return request<PaymentCallbackResult>(`/api/v1/dev/orders/${orderId}/pay`, {
    method: "POST"
  });
}

export async function requestRefund(
  orderId: string,
  reason: string | null
): Promise<Refund> {
  return request<Refund>(`/api/v1/orders/${orderId}/refund`, {
    method: "POST",
    headers: { "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify({ reason })
  });
}

export async function fetchRefunds(): Promise<RefundPage> {
  return request<RefundPage>("/api/v1/admin/refunds?limit=100");
}

export async function fetchNotifications(): Promise<NotificationPage> {
  return request<NotificationPage>("/api/v1/admin/notifications?limit=100");
}

export async function fetchOutboxEvents(): Promise<OutboxPage> {
  return request<OutboxPage>("/api/v1/admin/outbox-events?limit=100");
}

export async function fetchMetricsText(): Promise<string> {
  const response = await fetch("/metrics", {
    headers: { Accept: "text/plain" }
  });
  if (!response.ok) {
    throw new Error(`Metrics endpoint returned ${response.status}`);
  }
  return response.text();
}

export async function expirePendingOrders(): Promise<{ expired_orders: number }> {
  return request<{ expired_orders: number }>("/api/v1/dev/maintenance/expire-orders", {
    method: "POST"
  });
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<T> {
  const result = await requestWithResponse<T>(path, options, retryOnUnauthorized);
  return result.data;
}

async function requestWithResponse<T>(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<{ data: T; response: Response }> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  const response = await fetch(path, {
    ...options,
    headers,
    credentials: "include"
  });

  if (response.status === 401 && retryOnUnauthorized) {
    try {
      await refreshAuth();
      return requestWithResponse<T>(path, options, false);
    } catch {
      accessToken = null;
    }
  }

  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as {
      error?: { code?: string; message?: string; details?: unknown };
    } | null;
    throw new ApiError(
      response.status,
      payload?.error?.code ?? "REQUEST_FAILED",
      payload?.error?.message ?? `Request failed with status ${response.status}`,
      payload?.error?.details
    );
  }

  if (response.status === 204) {
    return { data: undefined as T, response };
  }
  return { data: (await response.json()) as T, response };
}


