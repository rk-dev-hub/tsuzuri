import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarCheck2, CheckCircle2, Lock, MoonStar } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { Badge, Button, Card, CardHeader, Empty, ErrorNote, PageHeader, Skeleton, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { ReservationDialog, StatusBadge } from "@/features/reservation";
import { api, qs } from "@/lib/api";
import { dateTime, longDate, shortDate, time, todayIso, weekdayOf, yen } from "@/lib/format";
import { useStoreId } from "@/lib/store";
import type { ClosingDay, Reservation, SalesReport } from "@/lib/types";

const STATE: Record<ClosingDay["state"], { label: string; tone: "brand" | "muted" | "warn" | "neutral" }> = {
  closed: { label: "締め済み", tone: "brand" },
  holiday: { label: "定休日", tone: "muted" },
  future: { label: "これから", tone: "neutral" },
  open: { label: "未締め", tone: "warn" },
};

function DayPanel({ storeId, day }: { storeId: string; day: ClosingDay }) {
  const client = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState<string | null>(null);
  const unfinished = useQuery({
    queryKey: ["closing-unfinished", storeId, day.date],
    queryFn: () => api<Reservation[]>(`/closings/unfinished${qs({ store_id: storeId, date: day.date })}`),
    enabled: day.state === "open",
  });
  const sales = useQuery({
    queryKey: ["reports", storeId, day.date, day.date],
    queryFn: () => api<SalesReport>(`/reports/sales${qs({ store_id: storeId, from: day.date, to: day.date })}`),
    enabled: day.state !== "future",
  });
  const close = useMutation({
    mutationFn: (completeUnfinished: boolean) => api("/closings", { json: { store_id: storeId, business_date: day.date, complete_unfinished: completeUnfinished } }),
    onSuccess: () => {
      for (const k of ["closings", "closing-unfinished", "dashboard", "reports", "reservations", "day-summary"]) void client.invalidateQueries({ queryKey: [k] });
      toast.success(`${shortDate(day.date)} の営業を終了しました`);
    },
  });
  const remaining = unfinished.data ?? [];

  return (
    <div className="flex flex-col gap-4">
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-muted text-xs">営業日</p>
            <h2 className="text-xl font-semibold tracking-tight">{longDate(day.date)}</h2>
          </div>
          <Badge tone={STATE[day.state].tone}>{STATE[day.state].label}</Badge>
        </div>
        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ["売上", sales.data ? yen(sales.data.total) : "—"],
            ["来店", `${day.completed}件`],
            ["未完了", `${day.unfinished}件`],
            ["キャンセル", `${day.cancelled}件`],
          ].map(([label, value]) => (
            <div key={label} className="bg-surface-2 rounded-xl px-3 py-2.5">
              <p className="text-muted text-xs">{label}</p>
              <p className="tabular text-lg font-semibold">{value}</p>
            </div>
          ))}
        </div>
        {sales.data && (sales.data.no_show_revenue > 0 || sales.data.expired_revenue > 0) ? (
          <p className="text-muted mt-3 text-xs">
            売上のうち 無断キャンセル分 {yen(sales.data.no_show_revenue)}・期限切れ分 {yen(sales.data.expired_revenue)}
          </p>
        ) : null}
        {day.state === "closed" ? (
          <p className="text-muted mt-4 flex items-center gap-1.5 text-[13px]">
            <Lock className="size-3.5" />
            {dateTime(day.closed_at)} に締めました。この日の予約は管理者だけが変更できます。
          </p>
        ) : null}
      </Card>

      {day.state === "open" ? (
        <Card>
          <CardHeader title="来店済みになっていない予約" description="来店済み・キャンセル・無断キャンセルのどれかにしてから締めます" />
          <div className="px-5 pb-5">
            {unfinished.isPending ? (
              <Skeleton className="h-16" />
            ) : remaining.length === 0 ? (
              <p className="bg-brand-soft text-brand-strong flex items-center gap-2 rounded-xl px-4 py-3 text-sm">
                <CheckCircle2 className="size-4" />
                すべての予約が片付いています
              </p>
            ) : (
              <ul className="flex flex-col gap-2">
                {remaining.map((r) => (
                  <li key={r.id}>
                    <button onClick={() => setOpen(r.id)} className="border-line hover:bg-surface-2 flex w-full items-center justify-between gap-3 rounded-xl border px-3 py-2.5 text-left">
                      <span className="tabular text-muted w-24 shrink-0 text-sm">
                        {time(r.start_at)}〜{time(r.end_at)}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{r.customer_name} 様</span>
                        <span className="text-muted block truncate text-xs">
                          {r.plan_name}・{r.staff_name}
                        </span>
                      </span>
                      <StatusBadge status={r.status} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="mt-4 flex flex-wrap justify-end gap-2">
              {remaining.length > 0 ? (
                <Button
                  onClick={async () => {
                    if (await toast.confirm({ title: `残りの ${remaining.length} 件を来店済みにして締めますか？`, body: "それぞれチケットを 1 回消化し、売上に計上します。", confirmLabel: "来店済みにして締める" })) close.mutate(true);
                  }}
                  loading={close.isPending && close.variables === true}
                >
                  残りを来店済みにして締める
                </Button>
              ) : null}
              <Button variant="primary" icon={<MoonStar className="size-4" />} onClick={() => close.mutate(false)} loading={close.isPending && close.variables === false} disabled={remaining.length > 0}>
                営業を終了する
              </Button>
            </div>
            <div className="mt-3">
              <ErrorNote error={close.error} />
            </div>
          </div>
        </Card>
      ) : null}
      <ReservationDialog reservationId={open} onClose={() => setOpen(null)} />
    </div>
  );
}

export default function ClosingPage() {
  const storeId = useStoreId();
  const [params, setParams] = useSearchParams();
  const { data, isPending } = useQuery({ queryKey: ["closings", storeId], queryFn: () => api<ClosingDay[]>(`/closings${qs({ store_id: storeId })}`) });
  const days = [...(data ?? [])].reverse();
  const today = todayIso();
  const firstOpen = days.find((d) => d.state === "open");
  const selectedDate = params.get("date") ?? firstOpen?.date ?? today;
  const selected = days.find((d) => d.date === selectedDate);
  const openCount = days.filter((d) => d.state === "open" && d.date < today).length;

  return (
    <div className="animate-in">
      <PageHeader title="営業終了" description="1 日の終わりに予約を片付けて締めます。締めた日の売上は確定します。" />
      {openCount > 0 ? (
        <div className="bg-warn-soft text-warn mb-4 rounded-xl px-4 py-3 text-sm">締めていない日が {openCount} 日あります。古い日から順に締めましょう。</div>
      ) : null}
      <div className="grid gap-5 lg:grid-cols-[300px_1fr]">
        <Card className="h-fit p-2">
          {isPending ? (
            <Skeleton className="h-80" />
          ) : (
            <ul className="flex flex-col" aria-label="直近 2 週間">
              {days.map((d) => (
                <li key={d.date}>
                  <button
                    onClick={() => setParams({ date: d.date })}
                    aria-current={d.date === selectedDate ? "date" : undefined}
                    className={cx("flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm", d.date === selectedDate ? "bg-brand-soft" : "hover:bg-surface-2")}
                  >
                    <span className={cx("tabular", weekdayOf(d.date) === "日" && "text-danger", weekdayOf(d.date) === "土" && "text-web")}>
                      {shortDate(d.date)}
                      {d.date === today ? <span className="text-brand ml-1.5 text-xs font-medium">今日</span> : null}
                    </span>
                    <Badge tone={STATE[d.state].tone}>{STATE[d.state].label}</Badge>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <div>{selected ? <DayPanel key={selected.date} storeId={storeId} day={selected} /> : isPending ? null : <Empty icon={<CalendarCheck2 className="size-5" />} title="日付を選んでください" />}</div>
      </div>
    </div>
  );
}
