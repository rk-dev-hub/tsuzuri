import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Globe, Pencil, Plus, Ticket } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Dialog, Empty, ErrorNote, Field, Input, PageHeader, Skeleton, Switch } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { yen } from "@/lib/format";
import { usePlans } from "@/lib/queries";
import { useStore } from "@/lib/store";
import type { Plan } from "@/lib/types";

type Form = { name: string; total_count: string; price: string; duration_minutes: string; valid_days: string; web_bookable: boolean };
const EMPTY: Form = { name: "", total_count: "1", price: "", duration_minutes: "60", valid_days: "", web_bookable: true };

function PlanDialog({ storeId, plan, onClose }: { storeId: string; plan: Plan | "new" | null; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const editing = plan && plan !== "new" ? plan : null;
  const [form, setForm] = useState<Form>(EMPTY);
  const [lastKey, setLastKey] = useState<string | null>(null);
  const key = plan === null ? null : editing ? editing.id : "new";
  if (key !== lastKey) {
    setLastKey(key);
    setForm(editing ? { name: editing.name, total_count: String(editing.total_count), price: String(editing.price), duration_minutes: String(editing.duration_minutes), valid_days: editing.valid_days ? String(editing.valid_days) : "", web_bookable: editing.web_bookable } : EMPTY);
  }
  const save = useMutation({
    mutationFn: () => {
      const body = { name: form.name.trim(), total_count: Number(form.total_count), price: Number(form.price), duration_minutes: Number(form.duration_minutes), valid_days: form.valid_days ? Number(form.valid_days) : null, web_bookable: form.web_bookable };
      return editing ? api(`/ticket-plans/${editing.id}`, { method: "PATCH", json: body }) : api("/ticket-plans", { json: { ...body, store_id: storeId } });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["ticket-plans"] });
      toast.success(editing ? "プランを更新しました" : "プランを追加しました");
      onClose();
    },
  });
  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });
  const perVisit = Number(form.total_count) > 0 && form.price ? Math.floor(Number(form.price) / Number(form.total_count)) : null;
  return (
    <Dialog
      open={plan !== null}
      onClose={onClose}
      title={editing ? "プランを編集" : "チケットプランを追加"}
      description="回数券・コース・1 回券をすべて「チケット」として扱います"
      footer={
        <>
          <Button onClick={onClose}>やめる</Button>
          <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending} disabled={!form.name.trim() || !form.price}>
            保存
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <Field label="プラン名" required>
            <Input value={form.name} onChange={set("name")} maxLength={100} placeholder="例: パーソナル 10回券" />
          </Field>
        </div>
        <Field label="回数" required>
          <Input type="number" min={1} max={100} value={form.total_count} onChange={set("total_count")} />
        </Field>
        <Field label="価格（税込）" required hint={perVisit !== null ? `1 回あたり ${yen(perVisit)}` : undefined}>
          <Input type="number" min={0} step={100} value={form.price} onChange={set("price")} />
        </Field>
        <Field label="1 回の時間（分）" required>
          <Input type="number" min={10} max={480} step={5} value={form.duration_minutes} onChange={set("duration_minutes")} />
        </Field>
        <Field label="有効日数" hint="空欄なら期限なし。購入日から数えます">
          <Input type="number" min={1} max={1095} value={form.valid_days} onChange={set("valid_days")} placeholder="例: 90" />
        </Field>
        <div className="sm:col-span-2">
          <Switch checked={form.web_bookable} onChange={(v) => setForm({ ...form, web_bookable: v })} label="予約アプリから予約できる" />
        </div>
      </div>
      {editing ? <p className="text-muted mt-4 text-xs">変更は、これから購入されるチケットに反映されます。購入済みのチケットの回数・金額は変わりません。</p> : null}
      <div className="mt-3">
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}

export default function PlansPage() {
  const { store } = useStore();
  const storeId = store?.id ?? null;
  const client = useQueryClient();
  const toast = useToast();
  const { data, isPending } = usePlans(storeId, true);
  const [target, setTarget] = useState<Plan | "new" | null>(null);
  const toggle = useMutation({
    mutationFn: (p: Plan) => api(`/ticket-plans/${p.id}`, { method: "PATCH", json: { is_active: !p.is_active } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["ticket-plans"] }),
    onError: toast.error,
  });
  return (
    <div className="animate-in">
      <PageHeader
        title="チケットプラン"
        description={`${store?.name ?? ""} で販売しているチケットです。使われていないプランは止めておけます。`}
        actions={
          <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setTarget("new")}>
            プランを追加
          </Button>
        }
      />
      {isPending ? (
        <Skeleton className="h-64" />
      ) : !data?.length ? (
        <Empty icon={<Ticket className="size-5" />} title="プランがありません" />
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {data.map((p) => (
            <Card key={p.id} className={`flex flex-col p-4 ${p.is_active ? "" : "opacity-60"}`}>
              <div className="flex items-start justify-between gap-2">
                <p className="font-semibold">{p.name}</p>
                <div className="flex gap-1">
                  {p.web_bookable ? (
                    <Badge tone="web" icon={<Globe className="size-3" />}>
                      Web
                    </Badge>
                  ) : null}
                  {!p.is_active ? <Badge tone="muted">販売停止</Badge> : null}
                </div>
              </div>
              <p className="tabular mt-2 text-2xl font-semibold tracking-tight">{yen(p.price)}</p>
              <p className="text-muted mt-1 text-[13px]">
                {p.total_count}回・1 回 {p.duration_minutes} 分・{p.valid_days ? `${p.valid_days} 日有効` : "期限なし"}
                {p.total_count > 1 ? `・1 回 ${yen(Math.floor(p.price / p.total_count))}` : ""}
              </p>
              <div className="mt-auto flex justify-end gap-2 pt-4">
                <Button variant="ghost" size="sm" onClick={() => toggle.mutate(p)}>
                  {p.is_active ? "販売を止める" : "販売を再開"}
                </Button>
                <Button size="sm" icon={<Pencil className="size-3.5" />} onClick={() => setTarget(p)}>
                  編集
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      {storeId ? <PlanDialog storeId={storeId} plan={target} onClose={() => setTarget(null)} /> : null}
    </div>
  );
}
