export type HealthState = "up" | "down" | "checking";

export interface DependencyHealth {
  status: "up" | "down";
  latency_ms: number;
  detail: string | null;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  checks: Record<string, DependencyHealth>;
}

export type NavigationId =
  | "overview"
  | "access"
  | "catalog"
  | "inventory"
  | "orders"
  | "payments"
  | "notifications"
  | "observability"
  | "audit";

export interface NavigationItem {
  id: NavigationId;
  label: string;
  shortLabel: string;
  stage: number;
  available: boolean;
  icon:
    | "overview"
    | "access"
    | "venue"
    | "inventory"
    | "order"
    | "payment"
    | "bell"
    | "metrics"
    | "audit";
}

export type MembershipRole = "TENANT_ADMIN" | "OPERATOR" | "SUPPORT" | "VIEWER";

export type Permission =
  | "tenant.read"
  | "organization.read"
  | "organization.manage"
  | "membership.read"
  | "membership.manage"
  | "audit.read"
  | "catalog.read"
  | "catalog.manage"
  | "inventory.read"
  | "order.create"
  | "order.pay"
  | "order.refund"
  | "order.read"
  | "order.cancel"
  | "notification.read"
  | "outbox.read";

export interface Principal {
  user_id: string;
  email: string;
  display_name: string;
  tenant_id: string;
  tenant_slug: string;
  tenant_name: string;
  membership_id: string;
  organization_id: string | null;
  organization_name: string | null;
  role: MembershipRole;
  permissions: Permission[];
}

export interface AuthResponse {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  user: Principal;
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  status: string;
  created_at: string;
}

export interface Membership {
  id: string;
  user_id: string;
  email: string;
  display_name: string;
  role: MembershipRole;
  status: string;
  organization_id: string | null;
  organization_name: string | null;
  created_at: string;
}

export interface MembershipPage {
  items: Membership[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditRecord {
  id: string;
  actor_email: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  outcome: string;
  request_id: string | null;
  trace_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AuditPage {
  items: AuditRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface Venue {
  id: string;
  organization_id: string;
  name: string;
  timezone: string;
  capacity: number;
  created_at: string;
}

export interface CatalogEvent {
  id: string;
  organization_id: string;
  venue_id: string;
  venue_name: string;
  title: string;
  slug: string;
  description: string | null;
  status: string;
  created_at: string;
}

export interface TicketType {
  id: string;
  session_id: string;
  name: string;
  price_minor: number;
  currency: string;
  status: string;
  capacity: number;
  reserved_qty: number;
  sold_qty: number;
  available_qty: number;
}

export interface EventSession {
  id: string;
  event_id: string;
  event_title: string;
  venue_name: string;
  starts_at: string;
  ends_at: string;
  sales_start_at: string;
  sales_end_at: string;
  status: string;
  ticket_types: TicketType[];
}

export interface Catalog {
  venues: Venue[];
  events: CatalogEvent[];
  sessions: EventSession[];
}

export type OrderStatus =
  | "PENDING_PAYMENT"
  | "PAID"
  | "CANCELLED"
  | "REFUNDING"
  | "REFUNDED";

export interface OrderItem {
  ticket_type_id: string;
  session_id: string;
  ticket_name: string;
  session_starts_at: string;
  quantity: number;
  unit_price_minor: number;
  subtotal_minor: number;
}

export interface Order {
  id: string;
  order_no: string;
  status: OrderStatus;
  currency: string;
  total_minor: number;
  expires_at: string;
  created_at: string;
  items: OrderItem[];
}

export interface OrderPage {
  items: Order[];
  total: number;
  limit: number;
  offset: number;
}

export interface PaymentCallbackResult {
  status: "PROCESSED" | "DUPLICATE" | "REJECTED";
  order_id: string;
  order_status: OrderStatus;
  reason: string;
  callback_body?: string;
  signature?: string;
  timestamp?: string;
}

export interface Refund {
  id: string;
  order_id: string;
  order_no: string;
  amount_minor: number;
  currency: string;
  status: "REQUESTED" | "PROCESSING" | "SUCCEEDED" | "FAILED";
  reason: string | null;
  provider_refund_id: string | null;
  created_at: string;
  processed_at: string | null;
}

export interface RefundPage {
  items: Refund[];
  total: number;
  limit: number;
  offset: number;
}

export interface Notification {
  id: string;
  order_id: string;
  order_no: string;
  kind: string;
  recipient_email: string;
  subject: string;
  body: string;
  status: "SENT" | "FAILED";
  sent_at: string;
}

export interface NotificationPage {
  items: Notification[];
  total: number;
  limit: number;
  offset: number;
}

export interface OutboxEvent {
  id: string;
  event_type: string;
  aggregate_type: string;
  aggregate_id: string;
  status: "PENDING" | "PROCESSING" | "PUBLISHED" | "FAILED";
  attempts: number;
  available_at: string;
  published_at: string | null;
  last_error: string | null;
  created_at: string;
}

export interface OutboxPage {
  items: OutboxEvent[];
  total: number;
  limit: number;
  offset: number;
}

