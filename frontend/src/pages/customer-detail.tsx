import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, CalendarPlus, ClipboardList, Footprints, Mail, NotebookPen, Pencil, Phone, Plus, Ticket, Trash2, Wand2 } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { AiLabel } from "@/components/brand";
import { Badge, Button, Card, CardHeader, Dialog, Empty, ErrorNote, Field, Select, Spinner, Tabs, Textarea, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { ReservationDialog, type ReservationDraft, ReservationFormDialog, StatusBadge } from "@/features/reservation";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ageOf, dateOf, dateTime, shortDate, time, todayIso, yen } from "@/lib/format";
import { NOTE_KIND, useCustomerTickets, usePlans, useStaffList } from "@/lib/queries";
import type { Customer, Note, NoteKind, Reservation, Source, TimelineEvent } from "@/lib/types";
import { CustomerFields, formOf, payloadOf } from "./customers";

const KIND_TONE: Record<NoteKind, "brand" | "ai" | "danger" | "web"> = { counseling: "web", session: "brand", condition: "danger", goal: "ai" };

function NotesPanel({ customer }: { customer: Customer }) {
  const client = useQueryClient();
  const toast = useToast();
  const { me, isAdmin } = useAuth();
  const [kind, setKind] = useState<NoteKind>("session");
  const [text, setText] = useState("");
  const [drafts, setDrafts] = useState<{ kind: NoteKind; content: string }[] | null>(null);
  const [draftSource, setDraftSource] = useState<Source>("ai");
  const notes = useQuery({ queryKey: ["notes", customer.id], queryFn: () => api<Note[]>(`/customers/${customer.id}/notes`) });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["notes", customer.id] });
    void client.invalidateQueries({ queryKey: ["timeline", customer.id] });
    void client.invalidateQueries({ queryKey: ["briefing"] });
  };
  const tidy = useMutation({
    mutationFn: () => api<{ items: { kind: NoteKind; content: string }[]; source: Source }>("/ai/note-draft", { json: { customer_id: customer.id, text, kind_hint: kind } }),
    onSuccess: (data) => {
      setDrafts(data.items);
      setDraftSource(data.source);
    },
    onError: toast.error,
  });
  const save = useMutation({
    mutationFn: async (items: { kind: NoteKind; content: string }[]) => {
      for (const item of items) await api(`/customers/${customer.id}/notes`, { json: item });
    },
    onSuccess: () => {
      setText("");
      setDrafts(null);
      refresh();
      toast.success("メモを保存しました");
    },
    onError: toast.error,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/customers/${customer.id}/notes/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success("メモを削除しました");
    },
    onError: toast.error,
  });
  return (
    <div className="flex flex-col gap-4">
      <Card className="p-4">
        <div className="mb-3 flex flex-wrap gap-1.5" role="radiogroup" aria-label="メモの種類">
          {(Object.keys(NOTE_KIND) as NoteKind[]).map((k) => (
            <button key={k} role="radio" aria-checked={kind === k} onClick={() => setKind(k)} className={cx("rounded-full border px-3 py-1 text-[12.5px] font-medium", kind === k ? "border-brand bg-brand-soft text-brand-strong" : "border-line text-muted")}>
              {NOTE_KIND[k]}
            </button>
          ))}
        </div>
        <Textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} placeholder="走り書きで OK。例: sq40×10×3 膝内に入る 次回BOX使う 体重-0.6" aria-label="メモ" />
        <div className="mt-3 flex flex-wrap justify-end gap-2">
          <Button variant="ai" icon={<Wand2 className="size-4" />} onClick={() => tidy.mutate()} loading={tidy.isPending} disabled={!text.trim()}>
            Tsuzuri で整える
          </Button>
          <Button variant="primary" onClick={() => save.mutate([{ kind, content: text.trim() }])} loading={save.isPending && !drafts} disabled={!text.trim()}>
            このまま保存
          </Button>
        </div>
        {drafts ? (
          <div className="border-ai-line bg-ai-soft mt-4 rounded-xl border p-4">
            <div className="mb-3 flex items-center justify-between">
              <AiLabel source={draftSource} />
              <span className="text-muted text-xs">下書きです。直してから保存できます</span>
            </div>
            <div className="flex flex-col gap-3">
              {drafts.map((d, i) => (
                <div key={i} className="flex flex-col gap-1.5">
                  <Select value={d.kind} onChange={(e) => setDrafts(drafts.map((x, j) => (j === i ? { ...x, kind: e.target.value as NoteKind } : x)))} className="h-8 w-40 text-[13px]" aria-label="種類">
                    {(Object.keys(NOTE_KIND) as NoteKind[]).map((k) => (
                      <option key={k} value={k}>
                        {NOTE_KIND[k]}
                      </option>
                    ))}
                  </Select>
                  <Textarea value={d.content} onChange={(e) => setDrafts(drafts.map((x, j) => (j === i ? { ...x, content: e.target.value } : x)))} className="bg-surface min-h-20" aria-label={`下書き ${i + 1}`} />
                </div>
              ))}
            </div>
            <div className="mt-3 flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setDrafts(null)}>
                破棄
              </Button>
              <Button variant="primary" onClick={() => save.mutate(drafts.filter((d) => d.content.trim()))} loading={save.isPending}>
                下書きを保存
              </Button>
            </div>
          </div>
        ) : null}
      </Card>
      {notes.data?.length === 0 ? <Empty icon={<NotebookPen className="size-5" />} title="メモはまだありません" /> : null}
      <ul className="flex flex-col gap-3">
        {notes.data?.map((n) => (
          <li key={n.id} className="card p-4">
            <div className="mb-2 flex items-center gap-2 text-xs">
              <Badge tone={KIND_TONE[n.kind]}>{NOTE_KIND[n.kind]}</Badge>
              <span className="text-muted">
                {dateTime(n.created_at)}・{n.author_name}
              </span>
              {n.author_id === me?.id || isAdmin ? (
                <Button
                  variant="ghost"
                  size="icon"
                  className="ml-auto size-7"
                  aria-label="メモを削除"
                  onClick={async () => {
                    if (await toast.confirm({ title: "このメモを削除しますか？", confirmLabel: "削除する", danger: true })) remove.mutate(n.id);
                  }}
                >
                  <Trash2 className="size-3.5" />
                </Button>
              ) : null}
            </div>
            <p className="text-[13.5px] leading-relaxed whitespace-pre-wrap">{n.content}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

const EVENT_DOT: Record<TimelineEvent["kind"], string> = {
  visit: "bg-brand",
  reservation: "bg-web",
  note: "bg-ai",
  ticket: "bg-ink",
  no_show: "bg-danger",
};

function TimelinePanel({ customerId, onOpen }: { customerId: string; onOpen: (id: string) => void }) {
  const { data, isPending } = useQuery({ queryKey: ["timeline", customerId], queryFn: () => api<TimelineEvent[]>(`/customers/${customerId}/timeline`) });
  if (isPending) return <Spinner />;
  if (!data?.length) return <Empty icon={<ClipboardList className="size-5" />} title="まだ記録がありません" />;
  return (
    <ol className="border-line relative ml-2 border-l pl-6">
      {data.map((e, i) => (
        <li key={`${e.kind}-${e.ref_id}-${i}`} className="relative pb-5">
          <span className={cx("ring-canvas absolute top-1.5 -left-[29px] size-2.5 rounded-full ring-4", EVENT_DOT[e.kind])} aria-hidden />
          <div className="flex flex-wrap items-baseline gap-x-2">
            <span className="text-muted tabular text-xs">{dateTime(e.at)}</span>
            {(e.kind === "reservation" || e.kind === "no_show" || e.kind === "visit") && e.ref_id ? (
              <button className="text-sm font-medium hover:underline" onClick={() => onOpen(e.ref_id!)}>
                {e.title}
              </button>
            ) : (
              <span className="text-sm font-medium">{e.title}</span>
            )}
            {e.staff_name ? <span className="text-muted text-xs">{e.staff_name}</span> : null}
          </div>
          {e.detail ? <p className={cx("text-muted mt-0.5 text-[13px] leading-relaxed whitespace-pre-wrap", e.kind === "note" && "line-clamp-4")}>{e.detail}</p> : null}
        </li>
      ))}
    </ol>
  );
}

function TicketsPanel({ customer }: { customer: Customer }) {
  const client = useQueryClient();
  const toast = useToast();
  const { data: tickets, isPending } = useCustomerTickets(customer.id);
  const { data: plans = [] } = usePlans(customer.store_id);
  const [granting, setGranting] = useState(false);
  const [planId, setPlanId] = useState("");
  const grant = useMutation({
    mutationFn: () => api(`/customers/${customer.id}/tickets`, { json: { ticket_plan_id: planId } }),
    onSuccess: () => {
      for (const k of ["customer-tickets", "customer", "timeline", "customers", "dashboard"]) void client.invalidateQueries({ queryKey: [k] });
      setGranting(false);
      toast.success("チケットを付与しました");
    },
  });
  const plan = plans.find((p) => p.id === planId);
  return (
    <div>
      <div className="mb-3 flex justify-end">
        <Button icon={<Plus className="size-4" />} onClick={() => { setPlanId(plans[0]?.id ?? ""); setGranting(true); }} disabled={!customer.is_active}>
          チケットを付与
        </Button>
      </div>
      {isPending ? <Spinner /> : null}
      {tickets?.length === 0 ? <Empty icon={<Ticket className="size-5" />} title="チケットはまだありません">店頭で購入されたら、ここから付与します。</Empty> : null}
      <div className="grid gap-3 md:grid-cols-2">
        {tickets?.map((t) => {
          const used = t.total_count - t.remaining_count;
          return (
            <Card key={t.id} className={cx("p-4", t.status !== "active" && "opacity-60")}>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-medium">{t.plan_name}</p>
                  <p className="text-muted text-xs">
                    {shortDate(dateOf(t.purchased_at))} 購入・{yen(t.price_paid)}
                  </p>
                </div>
                <Badge tone={t.status === "active" ? "brand" : t.status === "expired" ? "danger" : "neutral"}>{{ active: "利用中", completed: "使い切り", expired: "期限切れ" }[t.status]}</Badge>
              </div>
              <div className="mt-3 flex gap-1" aria-label={`${t.total_count} 回中 ${used} 回使用`}>
                {Array.from({ length: t.total_count }, (_, i) => (
                  <span key={i} className={cx("h-2 flex-1 rounded-full", i < used ? "bg-faint/50" : i < used + t.reserved_count ? "bg-web" : "brand-fill")} />
                ))}
              </div>
              <dl className="text-muted mt-3 grid grid-cols-3 gap-2 text-xs">
                <div>
                  <dt>残り</dt>
                  <dd className="text-ink tabular text-sm font-semibold">{t.remaining_count}/{t.total_count}</dd>
                </div>
                <div>
                  <dt>予約で使う予定</dt>
                  <dd className="text-ink tabular text-sm font-semibold">{t.reserved_count}</dd>
                </div>
                <div>
                  <dt>有効期限</dt>
                  <dd className="text-ink tabular text-sm font-semibold">{t.expires_at ? t.expires_at.replaceAll("-", "/") : "なし"}</dd>
                </div>
              </dl>
              {t.status === "active" ? <p className="text-muted mt-2 text-xs">前受金 {yen(t.deferred_revenue)}</p> : null}
            </Card>
          );
        })}
      </div>
      <Dialog
        open={granting}
        onClose={() => setGranting(false)}
        title="チケットを付与"
        description="店頭で購入されたチケットを記録します（全額支払い済みとして扱います）"
        size="sm"
        footer={
          <>
            <Button onClick={() => setGranting(false)}>やめる</Button>
            <Button variant="primary" onClick={() => grant.mutate()} loading={grant.isPending} disabled={!planId}>
              付与する
            </Button>
          </>
        }
      >
        <Field label="チケットプラン">
          <Select value={planId} onChange={(e) => setPlanId(e.target.value)}>
            {plans.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}（{p.total_count}回・{yen(p.price)}）
              </option>
            ))}
          </Select>
        </Field>
        {plan ? <p className="text-muted mt-3 text-[13px]">有効期限: {plan.valid_days ? `今日から ${plan.valid_days} 日` : "なし"}・1 回 {plan.duration_minutes} 分</p> : null}
        <div className="mt-3">
          <ErrorNote error={grant.error} />
        </div>
      </Dialog>
    </div>
  );
}

function WalkInDialog({ customer, open, onClose }: { customer: Customer; open: boolean; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const { data: tickets = [] } = useCustomerTickets(open ? customer.id : null);
  const { data: staff = [] } = useStaffList(customer.store_id);
  const { me } = useAuth();
  const plans = Array.from(new Map(tickets.filter((t) => t.status === "active" && t.bookable_count > 0).map((t) => [t.ticket_plan_id, t.plan_name])));
  const [planId, setPlanId] = useState("");
  const [staffId, setStaffId] = useState(me?.role === "staff" ? me.id : "");
  const record = useMutation({
    mutationFn: () => api("/visits", { json: { store_id: customer.store_id, customer_id: customer.id, staff_id: staffId, ticket_plan_id: planId || plans[0]?.[0] } }),
    onSuccess: () => {
      for (const k of ["customer-tickets", "customer", "timeline", "dashboard", "reports"]) void client.invalidateQueries({ queryKey: [k] });
      toast.success("来店を記録しました");
      onClose();
    },
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="来店を記録"
      description="予約なしで来店されたときに使います。チケットを 1 回消化します（期限の近いものから）"
      size="sm"
      footer={
        <>
          <Button onClick={onClose}>やめる</Button>
          <Button variant="primary" onClick={() => record.mutate()} loading={record.isPending} disabled={!plans.length || !staffId}>
            記録する
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {plans.length === 0 ? <p className="bg-warn-soft text-warn rounded-lg px-3 py-2 text-sm">使えるチケットがありません。</p> : (
          <Field label="使うチケット">
            <Select value={planId || plans[0][0]} onChange={(e) => setPlanId(e.target.value)}>
              {plans.map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <Field label="担当">
          <Select value={staffId} onChange={(e) => setStaffId(e.target.value)}>
            <option value="">選んでください</option>
            {staff.filter((s) => s.is_active).map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Select>
        </Field>
        <ErrorNote error={record.error} />
      </div>
    </Dialog>
  );
}

export default function CustomerDetailPage() {
  const { id = "" } = useParams();
  const client = useQueryClient();
  const toast = useToast();
  const [tab, setTab] = useState<"timeline" | "notes" | "tickets" | "profile">("timeline");
  const [draft, setDraft] = useState<ReservationDraft | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [walkIn, setWalkIn] = useState(false);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(formOf({} as Customer));
  const [cautionEdit, setCautionEdit] = useState<string | null>(null);
  const { data: c, isPending, error } = useQuery({ queryKey: ["customer", id], queryFn: () => api<Customer>(`/customers/${id}`) });
  const upcoming = useQuery({
    queryKey: ["reservations", "customer", id],
    queryFn: () => api<Reservation[]>(`/reservations?customer_id=${id}`),
    select: (rows) => rows.filter((r) => r.status === "confirmed" && dateOf(r.start_at) >= todayIso()).sort((a, b) => a.start_at.localeCompare(b.start_at)),
  });
  const update = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<Customer>(`/customers/${id}`, { method: "PATCH", json: body }),
    onSuccess: (data) => {
      client.setQueryData(["customer", id], data);
      void client.invalidateQueries({ queryKey: ["customers"] });
      void client.invalidateQueries({ queryKey: ["briefing"] });
      setEditing(false);
      setCautionEdit(null);
      toast.success("保存しました");
    },
  });
  if (isPending) return <Spinner />;
  if (error || !c) return <Empty title="お客様が見つかりません" />;
  const age = ageOf(c.birth_date);
  const next = upcoming.data?.[0];

  return (
    <div className="animate-in">
      <Link to="/customers" className="text-muted hover:text-ink mb-3 inline-flex items-center gap-1 text-[13px]">
        <ArrowLeft className="size-3.5" />
        顧客一覧
      </Link>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-4">
          <span className="brand-fill grid size-14 shrink-0 place-items-center rounded-2xl text-xl font-semibold">{c.name.slice(0, 1)}</span>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-[22px] font-semibold tracking-tight">{c.name}</h1>
              {c.rank ? <Badge tone="ai">{c.rank}</Badge> : null}
              {!c.is_active ? <Badge tone="muted">無効</Badge> : null}
            </div>
            <p className="text-muted mt-0.5 text-[13px]">
              {c.name_kana}
              {age !== null ? `・${age}歳` : ""}
              {c.gender ? `・${{ female: "女性", male: "男性", other: "その他", unanswered: "回答しない" }[c.gender] ?? ""}` : ""}
            </p>
            <div className="text-muted mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
              {c.phone ? <a href={`tel:${c.phone}`} className="hover:text-ink inline-flex items-center gap-1"><Phone className="size-3.5" />{c.phone}</a> : null}
              {c.email ? <span className="inline-flex items-center gap-1"><Mail className="size-3.5" />{c.email}{c.account_email ? <Badge tone="web" className="ml-1">予約アプリ利用中</Badge> : null}</span> : null}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button icon={<Footprints className="size-4" />} onClick={() => setWalkIn(true)} disabled={!c.is_active}>
            来店を記録
          </Button>
          <Button variant="primary" icon={<CalendarPlus className="size-4" />} onClick={() => setDraft({ customer: { id: c.id, name: c.name } })} disabled={!c.is_active}>
            予約を追加
          </Button>
        </div>
      </div>

      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          ["来店回数", `${c.visit_count}回`],
          ["最終来店", c.last_visit ? shortDate(c.last_visit) : "—"],
          ["次の予約", c.next_reservation ? `${shortDate(dateOf(c.next_reservation))} ${time(c.next_reservation)}` : "なし"],
          ["前受金", yen(c.deferred_total)],
        ].map(([label, value]) => (
          <Card key={label} className="px-4 py-3">
            <p className="text-muted text-xs">{label}</p>
            <p className="tabular mt-0.5 text-lg font-semibold">{value}</p>
          </Card>
        ))}
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
        <div className="min-w-0">
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { value: "timeline", label: "これまで" },
              { value: "notes", label: "メモ" },
              { value: "tickets", label: "チケット" },
              { value: "profile", label: "プロフィール" },
            ]}
          />
          <div className="pt-5">
            {tab === "timeline" ? <TimelinePanel customerId={c.id} onOpen={setOpen} /> : null}
            {tab === "notes" ? <NotesPanel customer={c} /> : null}
            {tab === "tickets" ? <TicketsPanel customer={c} /> : null}
            {tab === "profile" ? (
              <Card className="p-5">
                {editing ? (
                  <>
                    <CustomerFields form={form} setForm={setForm} withCaution={false} />
                    <div className="mt-4 flex justify-end gap-2">
                      <Button onClick={() => setEditing(false)}>やめる</Button>
                      <Button variant="primary" loading={update.isPending} onClick={() => { const { caution: _c, ...rest } = payloadOf(form); update.mutate(rest); }}>
                        保存
                      </Button>
                    </div>
                    <ErrorNote error={update.error} />
                  </>
                ) : (
                  <>
                    <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[120px_1fr]">
                      {[
                        ["生年月日", c.birth_date ? c.birth_date.replaceAll("-", "/") : "—"],
                        ["住所", c.address ?? "—"],
                        ["きっかけ", c.referral_source ?? "—"],
                        ["予約アプリ", c.account_email ? `${c.account_email} でログイン中` : "未利用"],
                        ["登録日", shortDate(dateOf(c.created_at))],
                      ].map(([k, v]) => (
                        <div key={k} className="contents">
                          <dt className="text-muted">{k}</dt>
                          <dd>{v}</dd>
                        </div>
                      ))}
                    </dl>
                    <div className="mt-5 flex flex-wrap justify-between gap-2">
                      <Button
                        variant="ghost"
                        className={c.is_active ? "text-danger" : ""}
                        onClick={async () => {
                          if (!c.is_active || (await toast.confirm({ title: "このお客様を無効にしますか？", body: "一覧に表示されなくなり、新しい予約もできなくなります。記録は残ります。", confirmLabel: "無効にする", danger: true }))) update.mutate({ is_active: !c.is_active });
                        }}
                      >
                        {c.is_active ? "無効にする" : "有効に戻す"}
                      </Button>
                      <Button icon={<Pencil className="size-4" />} onClick={() => { setForm(formOf(c)); setEditing(true); }}>
                        編集
                      </Button>
                    </div>
                  </>
                )}
              </Card>
            ) : null}
          </div>
        </div>

        <aside className="flex flex-col gap-4">
          <Card className={cx("p-4", c.caution && "border-danger/30")}>
            <div className="mb-2 flex items-center justify-between">
              <h2 className={cx("flex items-center gap-1.5 text-sm font-semibold", c.caution && "text-danger")}>
                <AlertTriangle className="size-4" />
                注意事項
              </h2>
              {cautionEdit === null ? (
                <Button variant="ghost" size="sm" onClick={() => setCautionEdit(c.caution ?? "")}>
                  編集
                </Button>
              ) : null}
            </div>
            {cautionEdit !== null ? (
              <>
                <Textarea value={cautionEdit} onChange={(e) => setCautionEdit(e.target.value)} maxLength={2000} aria-label="注意事項" />
                <div className="mt-2 flex justify-end gap-2">
                  <Button size="sm" onClick={() => setCautionEdit(null)}>やめる</Button>
                  <Button size="sm" variant="primary" loading={update.isPending} onClick={() => update.mutate({ caution: cautionEdit.trim() || null })}>
                    保存
                  </Button>
                </div>
              </>
            ) : (
              <p className={cx("text-[13.5px] leading-relaxed whitespace-pre-wrap", !c.caution && "text-muted")}>{c.caution ?? "特にありません"}</p>
            )}
          </Card>
          <Card>
            <CardHeader title="今後の予約" />
            {upcoming.data?.length ? (
              <ul className="flex flex-col gap-2 px-4 pb-4">
                {upcoming.data.slice(0, 5).map((r) => (
                  <li key={r.id}>
                    <button onClick={() => setOpen(r.id)} className="border-line hover:bg-surface-2 flex w-full items-center justify-between rounded-xl border px-3 py-2.5 text-left">
                      <span>
                        <span className="tabular block text-sm font-medium">{shortDate(dateOf(r.start_at))} {time(r.start_at)}</span>
                        <span className="text-muted text-xs">{r.plan_name}・{r.staff_name}</span>
                      </span>
                      <StatusBadge status={r.status} />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-muted px-5 pb-4 text-sm">予約はありません</p>
            )}
            {next ? <p className="text-muted px-5 pb-4 text-xs">予約を開くと Tsuzuri の来店前ブリーフィングが見られます。</p> : null}
          </Card>
        </aside>
      </div>

      <ReservationDialog
        reservationId={open}
        onClose={() => setOpen(null)}
        onEdit={(r) => {
          setOpen(null);
          setDraft({ id: r.id, customer: { id: r.customer_id, name: r.customer_name }, staffId: r.staff_id, date: dateOf(r.start_at), time: time(r.start_at), ticketId: r.customer_ticket_id, notes: r.notes });
        }}
      />
      <ReservationFormDialog storeId={c.store_id} draft={draft} onClose={() => setDraft(null)} />
      <WalkInDialog customer={c} open={walkIn} onClose={() => setWalkIn(false)} />
    </div>
  );
}
