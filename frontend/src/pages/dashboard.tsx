import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, CalendarCheck, CalendarDays, HeartHandshake, PiggyBank, ShieldAlert, Sparkles, TrendingDown, TrendingUp, Wallet } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router";
import { AiLabel } from "@/components/brand";
import { Badge, Button, Card, CardHeader, Empty, Skeleton, cx } from "@/components/ui";
import { ReservationDialog, SourceBadge, StatusBadge } from "@/features/reservation";
import { FOLLOW_TONE } from "@/pages/follow-ups-shared";
import { api, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { longDate, percent, relativeDays, shortDate, time, yen } from "@/lib/format";
import { useStore } from "@/lib/store";
import type { Dashboard } from "@/lib/types";

function greeting(): string {
  const hour = Number(new Intl.DateTimeFormat("ja-JP", { timeZone: "Asia/Tokyo", hour: "numeric", hourCycle: "h23" }).format(new Date()));
  if (hour < 4 || hour >= 18) return "こんばんは";
  if (hour < 11) return "おはようございます";
  return "こんにちは";
}

function Kpi({ icon, label, value, sub, tone = "brand" }: { icon: ReactNode; label: string; value: ReactNode; sub?: ReactNode; tone?: "brand" | "ai" | "web" | "warn" }) {
  const toneClass = { brand: "bg-brand-soft text-brand-strong", ai: "bg-ai-soft text-ai", web: "bg-web-soft text-web", warn: "bg-warn-soft text-warn" }[tone];
  return (
    <Card className="flex flex-col gap-3 p-4">
      <div className="flex items-center gap-2.5">
        <span className={cx("grid size-8 place-items-center rounded-[10px] [&_svg]:size-4", toneClass)}>{icon}</span>
        <span className="text-muted text-[13px] font-medium">{label}</span>
      </div>
      <div className="tabular text-[26px] leading-none font-semibold tracking-tight">{value}</div>
      {sub ? <div className="text-muted text-xs">{sub}</div> : null}
    </Card>
  );
}

export function DashboardPage() {
  const { me } = useAuth();
  const { storeId } = useStore();
  const [open, setOpen] = useState<string | null>(null);
  const { data, isPending } = useQuery({
    queryKey: ["dashboard", storeId],
    queryFn: () => api<Dashboard>(`/dashboard${qs({ store_id: storeId })}`),
    enabled: !!storeId,
    refetchInterval: 60_000,
  });
  const change = data?.kpi.month_change;
  const upcoming = (data?.today ?? []).filter((r) => r.status === "confirmed");
  const done = (data?.today ?? []).filter((r) => r.status !== "confirmed");

  return (
    <div className="animate-in">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-muted text-sm">{data ? longDate(data.date) : ""}</p>
          <h1 className="mt-0.5 text-[24px] font-semibold tracking-tight">
            {greeting()}、{me?.name.split(" ")[0]}さん
          </h1>
        </div>
        <Link to="/reservations">
          <Button variant="primary" icon={<CalendarDays className="size-4" />}>
            今日の予約表
          </Button>
        </Link>
      </div>

      {data?.unclosed_days.length ? (
        <Link to="/closing" className="bg-warn-soft text-warn mb-5 flex items-center gap-3 rounded-[14px] px-4 py-3 text-sm hover:brightness-[0.98]">
          <AlertTriangle className="size-4 shrink-0" />
          <span className="flex-1">
            営業終了の処理がまだの日があります（{data.unclosed_days.map((d) => shortDate(d)).join("、")}）
          </span>
          <ArrowRight className="size-4" />
        </Link>
      ) : null}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {isPending || !data ? (
          Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-[118px] rounded-[14px]" />)
        ) : (
          <>
            <Kpi icon={<CalendarCheck />} label="今日の予約" value={`${data.kpi.today_reservations}件`} sub={`これから ${data.kpi.today_remaining} 件・初回 ${data.kpi.today_first_visits} 件`} />
            <Kpi
              icon={<Wallet />}
              label="今月の売上"
              value={yen(data.kpi.month_sales)}
              sub={
                <span className={cx("inline-flex items-center gap-1", change != null && change < 0 ? "text-danger" : "text-brand")}>
                  {change != null && change < 0 ? <TrendingDown className="size-3.5" /> : <TrendingUp className="size-3.5" />}
                  前の期間比 {percent(change)}・来店 {data.kpi.month_visits} 件
                </span>
              }
            />
            <Kpi icon={<PiggyBank />} label="前受金の残高" value={yen(data.kpi.deferred_balance)} sub="未消化のチケット分" tone="web" />
            <Kpi icon={<HeartHandshake />} label="フォローが必要" value={`${data.kpi.follow_up_count}人`} sub="期限・来店間隔などから判定" tone="ai" />
          </>
        )}
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.5fr_1fr]">
        <Card>
          <CardHeader
            title="今日のお客様"
            description="名前を押すと、Tsuzuri の来店前ブリーフィングを確認できます"
            action={<Link to="/reservations" className="text-brand text-[13px] font-medium hover:underline">予約表へ</Link>}
          />
          {data && data.today.length === 0 ? (
            <Empty icon={<CalendarDays className="size-5" />} title="今日の予約はありません" />
          ) : (
            <ul className="divide-line divide-y px-2 pb-2">
              {[...upcoming, ...done].map((r) => (
                <li key={r.id}>
                  <button onClick={() => setOpen(r.id)} className={cx("hover:bg-surface-2 flex w-full items-center gap-4 rounded-xl px-3 py-3 text-left", r.status !== "confirmed" && "opacity-60")}>
                    <span className="w-14 shrink-0">
                      <span className="tabular block text-[15px] font-semibold">{time(r.start_at)}</span>
                      <span className="text-muted tabular block text-[11px]">〜{time(r.end_at)}</span>
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2">
                        <span className="truncate font-medium">{r.customer_name}</span>
                        {r.customer_has_caution ? <ShieldAlert className="text-danger size-4 shrink-0" aria-label="注意事項あり" /> : null}
                        {r.is_first_visit ? <Badge tone="warn">初回</Badge> : null}
                      </span>
                      <span className="text-muted block truncate text-xs">
                        {r.plan_name}・担当 {r.staff_name}
                      </span>
                    </span>
                    <span className="hidden items-center gap-1.5 sm:flex">
                      <SourceBadge source={r.source} />
                      <StatusBadge status={r.status} />
                    </span>
                    {r.status === "confirmed" ? (
                      <span className="text-ai bg-ai-soft border-ai-line hidden items-center gap-1 rounded-full border px-2.5 py-1 text-[11.5px] font-semibold md:inline-flex">
                        <Sparkles className="size-3" />
                        ブリーフィング
                      </span>
                    ) : null}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <CardHeader
            title={<AiLabel className="!text-[15px] [&>span:first-child]:size-6" />}
            description="声をかけたいお客様（理由はアプリが判定）"
            action={<Link to="/follow-ups" className="text-brand text-[13px] font-medium hover:underline">すべて見る</Link>}
          />
          {data && data.follow_ups.length === 0 ? (
            <Empty icon={<HeartHandshake className="size-5" />} title="いまフォローが必要なお客様はいません" />
          ) : (
            <ul className="flex flex-col gap-2 px-4 pb-4">
              {(data?.follow_ups ?? []).map((f) => (
                <li key={f.customer_id}>
                  <Link to={`/follow-ups?customer=${f.customer_id}`} className="border-line hover:bg-surface-2 flex items-center justify-between gap-3 rounded-xl border px-3.5 py-3">
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium">{f.name}</span>
                      <span className="text-muted text-xs">最終来店 {relativeDays(f.last_visit)}</span>
                    </span>
                    <Badge tone={FOLLOW_TONE[f.reason]}>{f.label}</Badge>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <ReservationDialog reservationId={open} onClose={() => setOpen(null)} />
    </div>
  );
}
