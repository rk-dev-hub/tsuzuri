import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CalendarClock, Check, Globe, Phone, Search, Ticket, UserRound, UserX, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { Badge, Button, Dialog, ErrorNote, Field, Input, Select, Textarea, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { api, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateOf, jstIso, longDate, time, todayIso } from "@/lib/format";
import { SOURCE_LABEL, STATUS_LABEL, useCustomerTickets, useStaffList } from "@/lib/queries";
import type { Customer, CustomerListItem, Reservation, ReservationStatus } from "@/lib/types";
import { BriefingPanel } from "./briefing";

export function StatusBadge({ status }: { status: ReservationStatus }) {
  const tone = { confirmed: "brand", completed: "neutral", cancelled: "muted", no_show: "danger" } as const;
  const icon = { confirmed: <CalendarClock className="size-3" />, completed: <Check className="size-3" />, cancelled: <X className="size-3" />, no_show: <UserX className="size-3" /> };
  return (
    <Badge tone={tone[status]} icon={icon[status]}>
      {STATUS_LABEL[status]}
    </Badge>
  );
}

export function SourceBadge({ source }: { source: Reservation["source"] }) {
  if (source === "web") return <Badge tone="web" icon={<Globe className="size-3" />}>Web</Badge>;
  if (source === "phone") return <Badge tone="muted" icon={<Phone className="size-3" />}>電話</Badge>;
  return null;
}

function invalidateAll(client: ReturnType<typeof useQueryClient>) {
  for (const key of ["reservations", "day-summary", "dashboard", "customer", "customer-tickets", "timeline", "closings", "follow-ups", "reports"]) {
    void client.invalidateQueries({ queryKey: [key] });
  }
}

export function ReservationDialog({ reservationId, onClose, onEdit }: { reservationId: string | null; onClose: () => void; onEdit?: (r: Reservation) => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const { isAdmin } = useAuth();
  const { data: r } = useQuery({
    queryKey: ["reservation", reservationId],
    queryFn: () => api<Reservation>(`/reservations/${reservationId}`),
    enabled: !!reservationId,
  });
  const { data: customer } = useQuery({
    queryKey: ["customer", r?.customer_id],
    queryFn: () => api<Customer>(`/customers/${r!.customer_id}`),
    enabled: !!r,
  });
  const change = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<Reservation>(`/reservations/${reservationId}`, { method: "PATCH", json: body }),
    onSuccess: (data) => {
      client.setQueryData(["reservation", reservationId], data);
      invalidateAll(client);
      toast.success(`「${STATUS_LABEL[data.status]}」にしました`);
    },
    onError: toast.error,
  });
  const restore = useMutation({
    mutationFn: () => api<Reservation>(`/reservations/${reservationId}/restore`, { method: "POST" }),
    onSuccess: (data) => {
      client.setQueryData(["reservation", reservationId], data);
      invalidateAll(client);
      toast.success("予約に戻しました（来店記録とチケットの消化を取り消しました）");
    },
    onError: toast.error,
  });
  const setStatus = async (status: ReservationStatus) => {
    const texts: Partial<Record<ReservationStatus, [string, string]>> = {
      cancelled: ["予約をキャンセルしますか？", "チケットは消化されず、予約に使える回数に戻ります。"],
      no_show: ["無断キャンセルにしますか？", "チケットを 1 回消化し、無断キャンセル分として売上に計上します。"],
    };
    const text = texts[status];
    if (text && !(await toast.confirm({ title: text[0], body: text[1], confirmLabel: STATUS_LABEL[status] + "にする", danger: true }))) return;
    change.mutate({ status });
  };

  const future = r ? dateOf(r.start_at) > todayIso() : false;
  return (
    <Dialog
      open={!!reservationId}
      onClose={onClose}
      size="lg"
      title={r ? `${r.customer_name} 様` : "予約"}
      description={r ? `${longDate(dateOf(r.start_at))} ${time(r.start_at)}〜${time(r.end_at)}` : undefined}
      footer={
        r ? (
          r.status === "confirmed" ? (
            <>
              <Button variant="ghost" onClick={() => void setStatus("cancelled")} disabled={change.isPending}>
                キャンセル
              </Button>
              <Button variant="ghost" className="text-danger" onClick={() => void setStatus("no_show")} disabled={change.isPending || future}>
                無断キャンセル
              </Button>
              {onEdit ? <Button onClick={() => onEdit(r)}>日時・担当を変更</Button> : null}
              <Button variant="primary" icon={<Check className="size-4" />} onClick={() => change.mutate({ status: "completed" })} loading={change.isPending} disabled={future} title={future ? "当日以降に完了にできます" : undefined}>
                来店済みにする
              </Button>
            </>
          ) : r.status === "completed" && isAdmin ? (
            <Button onClick={() => restore.mutate()} loading={restore.isPending}>
              予約に戻す
            </Button>
          ) : undefined
        ) : undefined
      }
    >
      {r ? (
        <div className="grid gap-5 md:grid-cols-[1fr_1.15fr]">
          <div className="flex flex-col gap-4">
            {customer?.caution ? (
              <div className="bg-danger-soft text-danger flex gap-2 rounded-xl px-3.5 py-3 text-[13px] leading-relaxed">
                <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                <div>
                  <p className="font-semibold">注意事項</p>
                  <p className="text-ink/90 dark:text-ink">{customer.caution}</p>
                </div>
              </div>
            ) : null}
            <div className="flex flex-wrap gap-1.5">
              <StatusBadge status={r.status} />
              <SourceBadge source={r.source} />
              {r.is_first_visit ? <Badge tone="warn">初回</Badge> : null}
            </div>
            <dl className="grid grid-cols-[88px_1fr] gap-x-3 gap-y-2.5 text-[13.5px]">
              <dt className="text-muted">お客様</dt>
              <dd>
                <Link to={`/customers/${r.customer_id}`} className="text-brand font-medium hover:underline">
                  {r.customer_name}
                </Link>
                {r.customer_kana ? <span className="text-muted ml-1.5 text-xs">{r.customer_kana}</span> : null}
              </dd>
              <dt className="text-muted">担当</dt>
              <dd>{r.staff_name}{!r.staff_active ? <span className="text-muted">（無効）</span> : null}</dd>
              <dt className="text-muted">チケット</dt>
              <dd>
                {r.plan_name}
                <span className="text-muted ml-1.5 tabular">残り {r.ticket_remaining}/{r.ticket_total}</span>
              </dd>
              <dt className="text-muted">受付</dt>
              <dd>{SOURCE_LABEL[r.source]}</dd>
              {customer ? (
                <>
                  <dt className="text-muted">来店</dt>
                  <dd className="tabular">{customer.visit_count} 回{customer.last_visit ? `（前回 ${customer.last_visit.replaceAll("-", "/")}）` : ""}</dd>
                </>
              ) : null}
            </dl>
            {r.notes ? (
              <div className="bg-surface-2 rounded-xl px-3.5 py-3 text-[13px]">
                <p className="text-muted mb-0.5 text-[11.5px] font-semibold">ご要望・メモ</p>
                <p className="leading-relaxed whitespace-pre-wrap">{r.notes}</p>
              </div>
            ) : null}
            {future && r.status === "confirmed" ? <p className="text-muted text-xs">来店済み・無断キャンセルは予約日の当日から操作できます。</p> : null}
          </div>
          {r.status === "confirmed" || r.status === "completed" ? <BriefingPanel reservationId={r.id} /> : null}
        </div>
      ) : (
        <div className="h-40" />
      )}
    </Dialog>
  );
}

export function CustomerPicker({ storeId, value, onChange }: { storeId: string; value: { id: string; name: string } | null; onChange: (c: { id: string; name: string } | null) => void }) {
  const [q, setQ] = useState("");
  const { data } = useQuery({
    queryKey: ["customers", storeId, "picker", q],
    queryFn: () => api<{ items: CustomerListItem[] }>(`/customers${qs({ store_id: storeId, q, sort: q ? "name" : "recent" })}`),
    enabled: !value,
    placeholderData: (prev) => prev,
  });
  if (value) {
    return (
      <div className="border-line bg-surface-2 flex h-10 items-center justify-between rounded-[10px] border px-3 text-sm">
        <span className="flex items-center gap-2">
          <UserRound className="text-muted size-4" />
          {value.name}
        </span>
        <Button variant="ghost" size="sm" onClick={() => onChange(null)}>
          変更
        </Button>
      </div>
    );
  }
  return (
    <div>
      <div className="relative">
        <Search className="text-faint absolute top-3 left-3 size-4" />
        <Input placeholder="名前・フリガナ・電話番号で検索" value={q} onChange={(e) => setQ(e.target.value)} className="pl-9" aria-label="お客様を検索" autoFocus />
      </div>
      <ul className="border-line mt-2 max-h-52 overflow-y-auto rounded-[10px] border">
        {(data?.items ?? []).slice(0, 8).map((c) => (
          <li key={c.id}>
            <button type="button" onClick={() => onChange({ id: c.id, name: c.name })} className="hover:bg-surface-2 flex w-full items-center justify-between px-3 py-2 text-left text-sm">
              <span>
                {c.name}
                <span className="text-muted ml-2 text-xs">{c.name_kana}</span>
              </span>
              <span className="text-muted text-xs tabular">予約可 {c.bookable_count} 回</span>
            </button>
          </li>
        ))}
        {data && data.items.length === 0 ? <li className="text-muted px-3 py-3 text-sm">見つかりません</li> : null}
      </ul>
    </div>
  );
}

export interface ReservationDraft {
  id?: string;
  customer?: { id: string; name: string } | null;
  staffId?: string;
  date?: string;
  time?: string;
  ticketId?: string;
  notes?: string | null;
}

export function ReservationFormDialog({ storeId, draft, onClose, onSaved }: { storeId: string; draft: ReservationDraft | null; onClose: () => void; onSaved?: (r: Reservation) => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const editing = !!draft?.id;
  const [customer, setCustomer] = useState<{ id: string; name: string } | null>(null);
  const [staffId, setStaffId] = useState("");
  const [date, setDate] = useState(todayIso());
  const [startTime, setStartTime] = useState("10:00");
  const [ticketId, setTicketId] = useState("");
  const [source, setSource] = useState<"manual" | "phone">("manual");
  const [notes, setNotes] = useState("");
  useEffect(() => {
    if (!draft) return;
    setCustomer(draft.customer ?? null);
    setStaffId(draft.staffId ?? "");
    setDate(draft.date ?? todayIso());
    setStartTime(draft.time ?? "10:00");
    setTicketId(draft.ticketId ?? "");
    setNotes(draft.notes ?? "");
    setSource("manual");
  }, [draft]);
  const { data: staff = [] } = useStaffList(storeId);
  const { data: tickets = [] } = useCustomerTickets(customer?.id);
  const usable = useMemo(() => tickets.filter((t) => t.status === "active" && (t.bookable_count > 0 || t.id === draft?.ticketId)), [tickets, draft?.ticketId]);
  useEffect(() => {
    if (!editing && usable.length && !usable.some((t) => t.id === ticketId)) setTicketId(usable[0].id);
  }, [usable, ticketId, editing]);
  const save = useMutation({
    mutationFn: () =>
      editing
        ? api<Reservation>(`/reservations/${draft!.id}`, { method: "PATCH", json: { start_at: jstIso(date, startTime), staff_id: staffId, customer_ticket_id: ticketId, notes } })
        : api<Reservation>("/reservations", {
            json: { store_id: storeId, customer_id: customer!.id, staff_id: staffId, customer_ticket_id: ticketId, start_at: jstIso(date, startTime), source, notes: notes || null },
          }),
    onSuccess: (r) => {
      invalidateAll(client);
      client.setQueryData(["reservation", r.id], r);
      toast.success(editing ? "予約を変更しました" : "予約を追加しました");
      onSaved?.(r);
      onClose();
    },
  });
  const ready = customer && staffId && ticketId && date && startTime;
  return (
    <Dialog
      open={!!draft}
      onClose={onClose}
      title={editing ? "予約を変更" : "予約を追加"}
      footer={
        <>
          <Button onClick={onClose}>やめる</Button>
          <Button variant="primary" disabled={!ready} loading={save.isPending} onClick={() => save.mutate()}>
            {editing ? "変更する" : "予約する"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <Field label="お客様" required>
          {editing ? <div className="text-sm font-medium">{customer?.name}</div> : <CustomerPicker storeId={storeId} value={customer} onChange={setCustomer} />}
        </Field>
        {customer ? (
          <Field label="使うチケット" required hint={usable.length === 0 ? undefined : "所要時間はチケットのプランで決まります"}>
            {usable.length === 0 ? (
              <p className="bg-warn-soft text-warn flex items-center gap-2 rounded-[10px] px-3 py-2 text-[13px]">
                <Ticket className="size-4" />
                予約に使えるチケットがありません。先にお客様の画面でチケットを付与してください。
              </p>
            ) : (
              <Select value={ticketId} onChange={(e) => setTicketId(e.target.value)}>
                {usable.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.plan_name}（{t.duration_minutes}分・予約可 {t.bookable_count} 回{t.expires_at ? `・${t.expires_at.replaceAll("-", "/")} まで` : ""}）
                  </option>
                ))}
              </Select>
            )}
          </Field>
        ) : null}
        <div className="grid grid-cols-2 gap-3">
          <Field label="日付" htmlFor="r-date" required>
            <Input id="r-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </Field>
          <Field label="開始時刻" htmlFor="r-time" required>
            <Input id="r-time" type="time" step={300} value={startTime} onChange={(e) => setStartTime(e.target.value)} />
          </Field>
        </div>
        <Field label="担当" required>
          <Select value={staffId} onChange={(e) => setStaffId(e.target.value)}>
            <option value="">選んでください</option>
            {staff.filter((s) => s.is_active).map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Select>
        </Field>
        {!editing ? (
          <Field label="受付方法">
            <div className="flex gap-2">
              {(["manual", "phone"] as const).map((v) => (
                <button key={v} type="button" onClick={() => setSource(v)} className={cx("rounded-lg border px-3 py-1.5 text-sm", source === v ? "border-brand bg-brand-soft text-brand-strong" : "border-line")} aria-pressed={source === v}>
                  {SOURCE_LABEL[v]}
                </button>
              ))}
            </div>
          </Field>
        ) : null}
        <Field label="メモ" htmlFor="r-notes">
          <Textarea id="r-notes" value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} className="min-h-16" placeholder="ご要望など" />
        </Field>
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}
