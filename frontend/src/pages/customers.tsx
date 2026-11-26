import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Search, ShieldAlert, UserPlus, Users } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Badge, Button, Card, Dialog, Empty, ErrorNote, Field, Input, PageHeader, Select, Skeleton, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { api, qs } from "@/lib/api";
import { dateTime, num, relativeDays } from "@/lib/format";
import { useStore } from "@/lib/store";
import type { Customer, CustomerListItem } from "@/lib/types";

type CustomerForm = {
  name: string;
  name_kana: string;
  gender: string;
  birth_date: string;
  phone: string;
  email: string;
  address: string;
  referral_source: string;
  rank: string;
  caution: string;
};

export const EMPTY_FORM: CustomerForm = { name: "", name_kana: "", gender: "", birth_date: "", phone: "", email: "", address: "", referral_source: "", rank: "", caution: "" };

export function formOf(c: Customer): CustomerForm {
  return {
    name: c.name,
    name_kana: c.name_kana ?? "",
    gender: c.gender ?? "",
    birth_date: c.birth_date ?? "",
    phone: c.phone ?? "",
    email: c.email ?? "",
    address: c.address ?? "",
    referral_source: c.referral_source ?? "",
    rank: c.rank ?? "",
    caution: c.caution ?? "",
  };
}

export function payloadOf(form: CustomerForm) {
  const out: Record<string, string | null> = {};
  for (const [k, v] of Object.entries(form)) out[k] = v.trim() === "" ? null : v.trim();
  return out;
}

export function CustomerFields({ form, setForm, withCaution = true }: { form: CustomerForm; setForm: (f: CustomerForm) => void; withCaution?: boolean }) {
  const set = (key: keyof CustomerForm) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="お名前" htmlFor="c-name" required>
        <Input id="c-name" value={form.name} onChange={set("name")} maxLength={100} required />
      </Field>
      <Field label="フリガナ" htmlFor="c-kana">
        <Input id="c-kana" value={form.name_kana} onChange={set("name_kana")} maxLength={100} />
      </Field>
      <Field label="電話番号" htmlFor="c-phone">
        <Input id="c-phone" type="tel" value={form.phone} onChange={set("phone")} maxLength={30} />
      </Field>
      <Field label="メールアドレス" htmlFor="c-email" hint="予約アプリのログインに使われます">
        <Input id="c-email" type="email" value={form.email} onChange={set("email")} />
      </Field>
      <Field label="性別" htmlFor="c-gender">
        <Select id="c-gender" value={form.gender} onChange={set("gender")}>
          <option value="">未設定</option>
          <option value="female">女性</option>
          <option value="male">男性</option>
          <option value="other">その他</option>
          <option value="unanswered">回答しない</option>
        </Select>
      </Field>
      <Field label="生年月日" htmlFor="c-birth">
        <Input id="c-birth" type="date" value={form.birth_date} onChange={set("birth_date")} />
      </Field>
      <Field label="ランク" htmlFor="c-rank">
        <Input id="c-rank" value={form.rank} onChange={set("rank")} maxLength={30} placeholder="VIP など" />
      </Field>
      <Field label="きっかけ" htmlFor="c-ref">
        <Input id="c-ref" value={form.referral_source} onChange={set("referral_source")} maxLength={50} placeholder="紹介・Instagram など" />
      </Field>
      <div className="sm:col-span-2">
        <Field label="住所" htmlFor="c-addr">
          <Input id="c-addr" value={form.address} onChange={set("address")} maxLength={255} />
        </Field>
      </div>
      {withCaution ? (
        <div className="sm:col-span-2">
          <Field label="注意事項" htmlFor="c-caution" hint="既往歴・禁忌など、担当全員が必ず確認すること">
            <Textarea id="c-caution" value={form.caution} onChange={set("caution")} maxLength={2000} className="min-h-20" />
          </Field>
        </div>
      ) : null}
    </div>
  );
}

export default function CustomersPage() {
  const { storeId } = useStore();
  const navigate = useNavigate();
  const toast = useToast();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const deferred = useDeferredValue(q);
  const sort = params.get("sort") ?? "recent";
  const page = Number(params.get("page") ?? 1);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const { data, isPending } = useQuery({
    queryKey: ["customers", storeId, deferred, sort, page],
    queryFn: () => api<{ items: CustomerListItem[]; total: number; page_size: number }>(`/customers${qs({ store_id: storeId, q: deferred, sort, page })}`),
    enabled: !!storeId,
    placeholderData: (prev) => prev,
  });
  const create = useMutation({
    mutationFn: () => api<Customer>("/customers", { json: { store_id: storeId, ...payloadOf(form) } }),
    onSuccess: (c) => {
      void client.invalidateQueries({ queryKey: ["customers"] });
      toast.success("お客様を登録しました");
      navigate(`/customers/${c.id}`);
    },
  });
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const setParam = (key: string, value: string) => setParams((p) => (p.set(key, value), key !== "page" && p.delete("page"), p));

  return (
    <div className="animate-in">
      <PageHeader
        title="顧客"
        description={data ? `${num(data.total)} 人` : undefined}
        actions={
          <Button variant="primary" icon={<UserPlus className="size-4" />} onClick={() => { setForm(EMPTY_FORM); setCreating(true); }}>
            お客様を登録
          </Button>
        }
      />
      <div className="mb-4 flex flex-wrap gap-2">
        <div className="relative min-w-60 flex-1">
          <Search className="text-faint absolute top-3 left-3 size-4" />
          <Input
            placeholder="名前・フリガナ・電話番号・メールで検索"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setParam("q", e.target.value);
            }}
            className="pl-9"
            aria-label="検索"
          />
        </div>
        <Select value={sort} onChange={(e) => setParam("sort", e.target.value)} className="w-44" aria-label="並び順">
          <option value="recent">最終来店が新しい順</option>
          <option value="next">次の予約が近い順</option>
          <option value="name">フリガナ順</option>
          <option value="created">登録が新しい順</option>
        </Select>
      </div>
      <Card className="overflow-hidden">
        {isPending ? (
          <div className="flex flex-col gap-2 p-4">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-12" />)}</div>
        ) : data && data.items.length === 0 ? (
          <Empty icon={<Users className="size-5" />} title={q ? "見つかりませんでした" : "まだお客様がいません"} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-sm">
              <thead className="text-muted border-line border-b text-left text-xs">
                <tr>
                  <th className="px-5 py-3 font-medium">お名前</th>
                  <th className="px-3 py-3 font-medium">電話番号</th>
                  <th className="px-3 py-3 text-right font-medium">来店</th>
                  <th className="px-3 py-3 font-medium">最終来店</th>
                  <th className="px-3 py-3 font-medium">次の予約</th>
                  <th className="px-5 py-3 text-right font-medium">予約可能回数</th>
                </tr>
              </thead>
              <tbody className="divide-line divide-y">
                {data?.items.map((c) => (
                  <tr key={c.id} className="hover:bg-surface-2/60 cursor-pointer" onClick={() => navigate(`/customers/${c.id}`)}>
                    <td className="px-5 py-3">
                      <Link to={`/customers/${c.id}`} className="flex items-center gap-2 font-medium" onClick={(e) => e.stopPropagation()}>
                        {c.name}
                        {c.has_caution ? <ShieldAlert className="text-danger size-3.5" aria-label="注意事項あり" /> : null}
                        {c.rank ? <Badge tone="ai">{c.rank}</Badge> : null}
                      </Link>
                      <span className="text-muted text-xs">{c.name_kana}</span>
                    </td>
                    <td className="text-muted tabular px-3 py-3">{c.phone ?? "—"}</td>
                    <td className="tabular px-3 py-3 text-right">{c.visit_count}回</td>
                    <td className="px-3 py-3">{relativeDays(c.last_visit)}</td>
                    <td className="px-3 py-3">{c.next_reservation ? dateTime(c.next_reservation) : <span className="text-faint">—</span>}</td>
                    <td className="tabular px-5 py-3 text-right">{c.bookable_count > 0 ? `${c.bookable_count}回` : <span className="text-faint">0回</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 ? (
          <div className="border-line flex items-center justify-between border-t px-4 py-2.5 text-sm">
            <span className="text-muted tabular">{page} / {pages} ページ</span>
            <div className="flex gap-1">
              <Button size="icon" aria-label="前のページ" disabled={page <= 1} onClick={() => setParam("page", String(page - 1))}>
                <ChevronLeft className="size-4" />
              </Button>
              <Button size="icon" aria-label="次のページ" disabled={page >= pages} onClick={() => setParam("page", String(page + 1))}>
                <ChevronRight className="size-4" />
              </Button>
            </div>
          </div>
        ) : null}
      </Card>
      <Dialog
        open={creating}
        onClose={() => setCreating(false)}
        title="お客様を登録"
        size="lg"
        footer={
          <>
            <Button onClick={() => setCreating(false)}>やめる</Button>
            <Button variant="primary" loading={create.isPending} disabled={!form.name.trim()} onClick={() => create.mutate()}>
              登録する
            </Button>
          </>
        }
      >
        <CustomerFields form={form} setForm={setForm} />
        <div className="mt-4">
          <ErrorNote error={create.error} />
        </div>
      </Dialog>
    </div>
  );
}
