import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Globe, MapPin, Pencil, Phone, Plus, Store as StoreIcon } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Dialog, Empty, ErrorNote, Field, Input, PageHeader, Skeleton, Switch } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { WEEKDAY_KEYS, WEEKDAY_LABEL, WeeklyHoursEditor, fullWeek } from "@/features/hours";
import { api, qs } from "@/lib/api";
import type { BookingSettings, Store, WeeklyHours } from "@/lib/types";

const DEFAULT_BOOKING: BookingSettings = { slot_interval_minutes: 30, min_lead_minutes: 120, max_advance_days: 60, cancel_deadline_hours: 24 };

type Form = { name: string; address: string; phone: string; hours: WeeklyHours; web: boolean; booking: BookingSettings };

function StoreDialog({ target, onClose }: { target: Store | "new" | null; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const editing = target && target !== "new" ? target : null;
  const [form, setForm] = useState<Form | null>(null);
  const [lastKey, setLastKey] = useState<string | null>(null);
  const key = target === null ? null : editing ? editing.id : "new";
  if (key !== lastKey) {
    setLastKey(key);
    setForm(
      editing
        ? { name: editing.name, address: editing.address ?? "", phone: editing.phone ?? "", hours: fullWeek(editing.business_hours), web: editing.web_booking_enabled, booking: editing.booking_settings }
        : { name: "", address: "", phone: "", hours: fullWeek(Object.fromEntries(WEEKDAY_KEYS.map((d) => [d, { open: "10:00", close: "20:00" }]))), web: false, booking: DEFAULT_BOOKING },
    );
  }
  const save = useMutation({
    mutationFn: () => {
      const f = form!;
      const body = { name: f.name.trim(), address: f.address.trim() || null, phone: f.phone.trim() || null, business_hours: f.hours, web_booking_enabled: f.web, booking_settings: f.booking };
      return editing ? api(`/stores/${editing.id}`, { method: "PATCH", json: body }) : api("/stores", { json: body });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["stores"] });
      void client.invalidateQueries({ queryKey: ["day-summary"] });
      toast.success(editing ? "店舗を更新しました" : "店舗を追加しました");
      onClose();
    },
  });
  if (!form) return null;
  const num = (k: keyof BookingSettings) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, booking: { ...form.booking, [k]: Number(e.target.value) } });
  return (
    <Dialog
      open={target !== null}
      onClose={onClose}
      size="lg"
      title={editing ? `${editing.name} を編集` : "店舗を追加"}
      footer={
        <>
          <Button onClick={onClose}>やめる</Button>
          <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending} disabled={!form.name.trim()}>
            保存
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-6">
        <section className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Field label="店舗名" required>
              <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} maxLength={100} />
            </Field>
          </div>
          <Field label="住所">
            <Input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} maxLength={255} />
          </Field>
          <Field label="電話番号">
            <Input type="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} maxLength={30} />
          </Field>
        </section>
        <section>
          <h3 className="mb-2 text-sm font-semibold">営業時間</h3>
          <WeeklyHoursEditor value={form.hours} onChange={(hours) => setForm({ ...form, hours })} offLabel="定休日" />
        </section>
        <section className="border-line rounded-xl border p-4">
          <Switch checked={form.web} onChange={(web) => setForm({ ...form, web })} label="予約アプリからの予約を受け付ける" />
          {form.web ? (
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <Field label="予約枠の刻み（分）">
                <Input type="number" min={10} max={120} step={5} value={form.booking.slot_interval_minutes} onChange={num("slot_interval_minutes")} />
              </Field>
              <Field label="何分前まで受け付けるか" hint="例: 120 なら開始 2 時間前まで">
                <Input type="number" min={0} max={10080} value={form.booking.min_lead_minutes} onChange={num("min_lead_minutes")} />
              </Field>
              <Field label="何日先まで受け付けるか">
                <Input type="number" min={1} max={180} value={form.booking.max_advance_days} onChange={num("max_advance_days")} />
              </Field>
              <Field label="キャンセルの締め切り（時間前）">
                <Input type="number" min={0} max={336} value={form.booking.cancel_deadline_hours} onChange={num("cancel_deadline_hours")} />
              </Field>
            </div>
          ) : null}
        </section>
      </div>
      <div className="mt-3">
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}

export default function StoresPage() {
  const client = useQueryClient();
  const toast = useToast();
  const [target, setTarget] = useState<Store | "new" | null>(null);
  const { data, isPending } = useQuery({ queryKey: ["stores", "all"], queryFn: () => api<Store[]>(`/stores${qs({ include_inactive: true })}`) });
  const toggle = useMutation({
    mutationFn: (s: Store) => api(`/stores/${s.id}`, { method: "PATCH", json: { is_active: !s.is_active } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["stores"] }),
    onError: toast.error,
  });
  return (
    <div className="animate-in">
      <PageHeader
        title="店舗"
        description="営業時間と、予約アプリでの受付条件を設定します。"
        actions={
          <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setTarget("new")}>
            店舗を追加
          </Button>
        }
      />
      {isPending ? (
        <Skeleton className="h-64" />
      ) : !data?.length ? (
        <Empty icon={<StoreIcon className="size-5" />} title="店舗がありません" />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {data.map((s) => (
            <Card key={s.id} className={`p-5 ${s.is_active ? "" : "opacity-60"}`}>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 className="text-lg font-semibold">{s.name}</h2>
                  <div className="text-muted mt-1 flex flex-col gap-0.5 text-[13px]">
                    {s.address ? (
                      <span className="flex items-center gap-1">
                        <MapPin className="size-3.5" />
                        {s.address}
                      </span>
                    ) : null}
                    {s.phone ? (
                      <span className="flex items-center gap-1">
                        <Phone className="size-3.5" />
                        {s.phone}
                      </span>
                    ) : null}
                  </div>
                </div>
                <div className="flex gap-1">
                  {s.web_booking_enabled ? (
                    <Badge tone="web" icon={<Globe className="size-3" />}>
                      Web 予約受付中
                    </Badge>
                  ) : (
                    <Badge tone="muted">Web 予約なし</Badge>
                  )}
                  {!s.is_active ? <Badge tone="muted">休止</Badge> : null}
                </div>
              </div>
              <div className="mt-4 grid grid-cols-7 gap-1 text-center text-xs">
                {WEEKDAY_KEYS.map((d) => {
                  const h = s.business_hours?.[d];
                  return (
                    <div key={d} className={`rounded-lg px-1 py-1.5 ${h ? "bg-surface-2" : "hatch text-faint"}`}>
                      <p className="font-medium">{WEEKDAY_LABEL[d]}</p>
                      <p className="tabular mt-0.5 leading-tight">{h ? <>{h.open}<br />{h.close}</> : "定休"}</p>
                    </div>
                  );
                })}
              </div>
              <div className="mt-4 flex justify-end gap-2">
                <Button variant="ghost" size="sm" onClick={async () => {
                  if (!s.is_active || (await toast.confirm({ title: `${s.name} を休止しますか？`, body: "店舗の切り替えや予約アプリに表示されなくなります。記録は残ります。", confirmLabel: "休止する", danger: true }))) toggle.mutate(s);
                }}>
                  {s.is_active ? "休止する" : "再開する"}
                </Button>
                <Button size="sm" icon={<Pencil className="size-3.5" />} onClick={() => setTarget(s)}>
                  編集
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      <StoreDialog target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
