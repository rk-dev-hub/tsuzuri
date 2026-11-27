export type Role = "admin" | "staff";
export type ReservationStatus = "confirmed" | "completed" | "cancelled" | "no_show";
export type NoteKind = "counseling" | "session" | "condition" | "goal";
export type Source = "ai" | "template";

export interface Me {
  id: string;
  name: string;
  email: string;
  role: Role;
  store: { id: string; name: string } | null;
  must_change_password: boolean;
  totp_enabled: boolean;
}

export type DayHours = { open: string; close: string } | null;
export type WeeklyHours = Partial<Record<Weekday, DayHours>>;
export type Weekday = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";

export interface BookingSettings {
  slot_interval_minutes: number;
  min_lead_minutes: number;
  max_advance_days: number;
  cancel_deadline_hours: number;
}

export interface Store {
  id: string;
  name: string;
  address: string | null;
  phone: string | null;
  business_hours: WeeklyHours | null;
  web_booking_enabled: boolean;
  booking_settings: BookingSettings;
  is_active: boolean;
}

export interface StaffUser {
  id: string;
  name: string;
  email: string;
  role: Role;
  store_id: string | null;
  weekly_shift: WeeklyHours | null;
  web_bookable: boolean;
  is_active: boolean;
  must_change_password: boolean;
  totp_enabled: boolean;
  last_login_at: string | null;
}

export interface Plan {
  id: string;
  store_id: string;
  name: string;
  total_count: number;
  price: number;
  duration_minutes: number;
  valid_days: number | null;
  web_bookable: boolean;
  is_active: boolean;
}

export interface CustomerListItem {
  id: string;
  store_id: string;
  name: string;
  name_kana: string | null;
  phone: string | null;
  email: string | null;
  rank: string | null;
  has_caution: boolean;
  is_active: boolean;
  visit_count: number;
  last_visit: string | null;
  next_reservation: string | null;
  bookable_count: number;
  created_at: string;
}

export interface Customer {
  id: string;
  store_id: string;
  name: string;
  name_kana: string | null;
  gender: string | null;
  birth_date: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  referral_source: string | null;
  rank: string | null;
  caution: string | null;
  is_active: boolean;
  created_at: string;
  account_email: string | null;
  visit_count: number;
  last_visit: string | null;
  next_reservation: string | null;
  deferred_total: number;
}

export interface Note {
  id: string;
  kind: NoteKind;
  content: string;
  created_at: string;
  author_id: string;
  author_name: string;
}

export interface CustomerTicket {
  id: string;
  ticket_plan_id: string;
  plan_name: string;
  duration_minutes: number;
  total_count: number;
  remaining_count: number;
  reserved_count: number;
  bookable_count: number;
  price_paid: number;
  deferred_revenue: number;
  purchased_at: string;
  expires_at: string | null;
  status: "active" | "completed" | "expired";
}

export interface TimelineEvent {
  kind: "visit" | "reservation" | "note" | "ticket" | "no_show";
  at: string;
  title: string;
  detail: string | null;
  staff_name: string | null;
  ref_id: string | null;
  status: string | null;
}

export interface Reservation {
  id: string;
  store_id: string;
  customer_id: string;
  customer_name: string;
  customer_kana: string | null;
  customer_has_caution: boolean;
  staff_id: string;
  staff_name: string;
  staff_active: boolean;
  customer_ticket_id: string;
  plan_name: string;
  ticket_remaining: number;
  ticket_total: number;
  start_at: string;
  end_at: string;
  status: ReservationStatus;
  source: "web" | "manual" | "phone";
  notes: string | null;
  is_first_visit: boolean;
}

export interface StaffDay {
  id: string;
  name: string;
  is_active: boolean;
  shift: { start: string; end: string } | null;
  off: boolean;
  booked_minutes: number;
  available_minutes: number | null;
}

export interface DaySummary {
  date: string;
  store_id: string;
  store_hours: { start: string; end: string } | null;
  holiday: boolean;
  closed: boolean;
  past: boolean;
  reservation_count: number;
  staff: StaffDay[];
}

export interface FollowUp {
  customer_id: string;
  name: string;
  name_kana: string | null;
  reason: FollowReason;
  label: string;
  reasons: ({ reason: FollowReason; label: string } & Record<string, unknown>)[];
  last_visit: string | null;
  days_since: number | null;
  visit_count: number;
  avg_interval: number | null;
  detail: Record<string, unknown>;
}

export type FollowReason = "ticket_expiring" | "interval_overdue" | "new_no_return" | "ticket_finished";

export interface Dashboard {
  date: string;
  store: { id: string; name: string };
  kpi: {
    today_reservations: number;
    today_remaining: number;
    today_first_visits: number;
    month_sales: number;
    month_change: number | null;
    month_visits: number;
    deferred_balance: number;
    follow_up_count: number;
  };
  today: Reservation[];
  follow_ups: FollowUp[];
  unclosed_days: string[];
}

export interface Briefing {
  recap: string;
  cautions: string;
  suggestion: string;
  conversation_starter: string;
  source: Source;
  generated_at: string;
  cached: boolean;
  rate_limited?: boolean;
}

export interface ClosingDay {
  date: string;
  state: "closed" | "holiday" | "future" | "open";
  closed_at: string | null;
  unfinished: number;
  completed: number;
  cancelled: number;
}

export interface Breakdown {
  name: string;
  amount: number;
  count: number;
}

export interface SalesReport {
  from: string;
  to: string;
  total: number;
  visit_sales: number;
  no_show_revenue: number;
  expired_revenue: number;
  visit_count: number;
  daily: { date: string; visit: number; no_show: number; expired: number }[];
  by_plan: Breakdown[];
  by_staff: (Breakdown & { plans?: Breakdown[] })[];
  previous: { from: string; to: string; total: number; visit_count: number; visit_sales: number };
  change: { total: number | null; visit_sales: number | null; visit_count: number | null };
  previous_by_plan: Breakdown[];
  previous_by_staff: Breakdown[];
  deferred_balance: number;
}

export interface AuditEntry {
  id: string;
  actor_label: string;
  action: string;
  target_type: string;
  target_id: string | null;
  store_id: string | null;
  detail: Record<string, unknown> | null;
  created_at: string;
}

export interface MailTemplate {
  key: string;
  label: string;
  subject: string;
  body: string;
  is_default: boolean;
  default_subject: string;
  default_body: string;
  placeholders: { name: string; description: string }[];
}

export interface BusinessSettings {
  business_name: string | null;
  effective_business_name: string;
  has_icon: boolean;
  icon_version: string | null;
  mail_from_name: string | null;
  mail_reply_to: string | null;
  sender_address: string;
  templates: MailTemplate[];
}
