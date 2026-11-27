import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, HeartHandshake, MessageSquareText, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { AiLabel } from "@/components/brand";
import { Badge, Button, Drawer, Empty, ErrorNote, PageHeader, Segmented, Skeleton, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { api, qs } from "@/lib/api";
import { relativeDays, shortDate } from "@/lib/format";
import { useStoreId } from "@/lib/store";
import type { FollowReason, FollowUp, Source } from "@/lib/types";
import { FOLLOW_TONE } from "./follow-ups-shared";

const FILTERS: { value: "all" | FollowReason; label: string }[] = [
  { value: "all", label: "すべて" },
  { value: "ticket_expiring", label: "期限が近い" },
  { value: "interval_overdue", label: "間隔が空いた" },
  { value: "new_no_return", label: "初回後に未来店" },
  { value: "ticket_finished", label: "使い切り" },
];

function whyText(f: FollowUp): string {
  const d = f.detail as Record<string, number | string | undefined>;
  switch (f.reason) {
    case "ticket_expiring":
      return `${d.plan ?? "チケット"}が残り ${d.remaining ?? "?"} 回のまま、${d.expires_at ? `${shortDate(String(d.expires_at))}（あと ${d.days_left} 日）に` : "もうすぐ"}期限を迎えます`;
    case "interval_overdue":
      return `いつもは約 ${Math.round(Number(d.avg_interval ?? f.avg_interval ?? 0))} 日おきの来店。前回から ${d.days_since ?? f.days_since ?? "?"} 日空いています`;
    case "new_no_return":
      return `初回来店から ${d.days_since ?? f.days_since ?? "?"} 日、次の予約がまだありません`;
    case "ticket_finished":
      return `回数券を使い切って ${d.finished_days_ago ?? "?"} 日。次のチケットがありません`;
  }
}

function MessageDrawer({ item, onClose }: { item: FollowUp | null; onClose: () => void }) {
  const toast = useToast();
  const [tone, setTone] = useState<"polite" | "casual">("polite");
  const [text, setText] = useState("");
  const [source, setSource] = useState<Source>("template");
  const [copied, setCopied] = useState(false);
  const make = useMutation({
    mutationFn: (t: "polite" | "casual") => api<{ message: string; source: Source }>("/ai/follow-up-message", { json: { customer_id: item!.customer_id, reason: item!.reason, tone: t } }),
    onSuccess: (data) => {
      setText(data.message);
      setSource(data.source);
    },
  });
  const { mutate } = make;
  useEffect(() => {
    if (item) {
      setText("");
      setCopied(false);
      mutate(tone);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [item?.customer_id, item?.reason]);
  return (
    <Drawer
      open={!!item}
      onClose={onClose}
      title={item ? `${item.name} 様への連絡文` : ""}
      footer={
        <>
          <Button icon={<RefreshCw className="size-4" />} onClick={() => mutate(tone)} loading={make.isPending}>
            作り直す
          </Button>
          <Button
            variant="primary"
            icon={copied ? <Check className="size-4" /> : <Copy className="size-4" />}
            disabled={!text}
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(text);
                setCopied(true);
                toast.success("コピーしました。LINE やメールに貼り付けて送れます");
              } catch {
                toast.error("コピーできませんでした。手動で選択してください");
              }
            }}
          >
            {copied ? "コピーしました" : "コピー"}
          </Button>
        </>
      }
    >
      {item ? (
        <div className="flex flex-col gap-4">
          <div className="bg-surface-2 rounded-xl px-4 py-3 text-[13px]">
            <Badge tone={FOLLOW_TONE[item.reason]}>{item.label}</Badge>
            <p className="text-muted mt-2 leading-relaxed">{whyText(item)}</p>
          </div>
          <Segmented
            label="文体"
            value={tone}
            onChange={(t) => {
              setTone(t);
              mutate(t);
            }}
            items={[
              { value: "polite", label: "ていねい" },
              { value: "casual", label: "親しみやすく" },
            ]}
          />
          <div className="border-ai-line bg-ai-soft rounded-xl border p-3">
            <div className="mb-2 flex items-center justify-between">
              <AiLabel source={source} />
              <span className="text-muted text-xs">送る前に読み直してください</span>
            </div>
            {make.isPending && !text ? (
              <div className="flex flex-col gap-2 py-2">
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-5/6" />
                <Skeleton className="h-4 w-2/3" />
              </div>
            ) : (
              <Textarea value={text} onChange={(e) => setText(e.target.value)} className="bg-surface min-h-56" aria-label="連絡文" />
            )}
          </div>
          <ErrorNote error={make.error} />
          <p className="text-muted text-xs leading-relaxed">Tsuzuri は文面を作るだけで、送信はしません。お客様の名前は Tsuzuri には渡さず、画面に表示するときに差し込んでいます。</p>
        </div>
      ) : null}
    </Drawer>
  );
}

export default function FollowUpsPage() {
  const storeId = useStoreId();
  const client = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const filter = (params.get("reason") as FollowReason | null) ?? "all";
  const [selected, setSelected] = useState<FollowUp | null>(null);
  const { data, isPending } = useQuery({ queryKey: ["follow-ups", storeId], queryFn: () => api<FollowUp[]>(`/follow-ups${qs({ store_id: storeId })}`) });
  const focus = params.get("customer");
  useEffect(() => {
    if (focus && data) {
      const hit = data.find((f) => f.customer_id === focus);
      if (hit) setSelected(hit);
    }
  }, [focus, data]);
  const dismiss = useMutation({
    mutationFn: (f: FollowUp) => api("/follow-ups/dismiss", { json: { customer_id: f.customer_id, reason: f.reason } }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["follow-ups"] });
      void client.invalidateQueries({ queryKey: ["dashboard"] });
      toast.success("対応済みにしました");
    },
    onError: toast.error,
  });
  const rows = (data ?? []).filter((f) => filter === "all" || f.reason === filter || f.reasons.some((r) => r.reason === filter));
  const counts = Object.fromEntries(FILTERS.map((x) => [x.value, (data ?? []).filter((f) => x.value === "all" || f.reason === x.value || f.reasons.some((r) => r.reason === x.value)).length]));

  return (
    <div className="animate-in">
      <PageHeader title="フォロー" description="しばらく来ていない方や、チケットの期限が近い方を、来店の記録から自動で見つけます。" />
      <div className="mb-4 flex flex-wrap gap-1.5" role="tablist" aria-label="理由で絞り込み">
        {FILTERS.map((f) => (
          <button
            key={f.value}
            role="tab"
            aria-selected={filter === f.value}
            onClick={() => setParams(f.value === "all" ? {} : { reason: f.value })}
            className={`rounded-full border px-3.5 py-1.5 text-[13px] font-medium transition ${filter === f.value ? "border-brand bg-brand-soft text-brand-strong" : "border-line text-muted hover:text-ink"}`}
          >
            {f.label}
            <span className="tabular ml-1.5 opacity-70">{counts[f.value] ?? 0}</span>
          </button>
        ))}
      </div>
      {isPending ? (
        <div className="grid gap-3 md:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-36" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <Empty icon={<HeartHandshake className="size-5" />} title="今はフォローが必要な方はいません">来店の記録が増えると、ここに自動で並びます。</Empty>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {rows.map((f) => (
            <article key={f.customer_id} className="card flex flex-col p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <Link to={`/customers/${f.customer_id}`} className="text-[15px] font-semibold hover:underline">
                    {f.name}
                  </Link>
                  <p className="text-muted text-xs">{f.name_kana}</p>
                </div>
                <div className="flex flex-wrap justify-end gap-1">
                  {f.reasons.map((r) => (
                    <Badge key={r.reason} tone={FOLLOW_TONE[r.reason]}>
                      {r.label}
                    </Badge>
                  ))}
                </div>
              </div>
              <p className="mt-3 text-[13.5px] leading-relaxed">{whyText(f)}</p>
              <dl className="text-muted mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs">
                <div>
                  <dt className="inline">最終来店 </dt>
                  <dd className="text-ink tabular inline font-medium">{f.last_visit ? `${shortDate(f.last_visit)}（${relativeDays(f.last_visit)}）` : "—"}</dd>
                </div>
                <div>
                  <dt className="inline">来店 </dt>
                  <dd className="text-ink tabular inline font-medium">{f.visit_count}回</dd>
                </div>
              </dl>
              <div className="mt-4 flex justify-end gap-2 pt-1">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={async () => {
                    if (await toast.confirm({ title: `${f.name} 様を対応済みにしますか？`, body: "同じ理由ではしばらく表示されなくなります。状況が変われば、また表示されます。", confirmLabel: "対応済みにする" })) dismiss.mutate(f);
                  }}
                >
                  対応済み
                </Button>
                <Button variant="ai" size="sm" icon={<MessageSquareText className="size-4" />} onClick={() => setSelected(f)}>
                  連絡文をつくる
                </Button>
              </div>
            </article>
          ))}
        </div>
      )}
      <MessageDrawer
        item={selected}
        onClose={() => {
          setSelected(null);
          if (focus) setParams({});
        }}
      />
    </div>
  );
}
