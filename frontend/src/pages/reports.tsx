import { useMutation, useQuery } from "@tanstack/react-query";
import { BarChart3, Sparkles, Table2, TrendingDown, TrendingUp } from "lucide-react";
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AiLabel } from "@/components/brand";
import { Button, Card, CardHeader, Empty, ErrorNote, Input, PageHeader, Segmented, Skeleton, cx } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { addDays, num, percent, shortDate, todayIso, yen } from "@/lib/format";
import { useStoreId } from "@/lib/store";
import type { Breakdown, SalesReport, Source } from "@/lib/types";

type Preset = "this_month" | "last_month" | "last_30" | "custom";

function rangeOf(preset: Preset, today = todayIso()): { from: string; to: string } {
  const [y, m] = today.split("-").map(Number);
  if (preset === "this_month") return { from: `${today.slice(0, 7)}-01`, to: today };
  if (preset === "last_month") {
    const first = new Date(Date.UTC(y, m - 2, 1));
    const last = new Date(Date.UTC(y, m - 1, 0));
    return { from: first.toISOString().slice(0, 10), to: last.toISOString().slice(0, 10) };
  }
  return { from: addDays(today, -29), to: today };
}

const SERIES = [
  { key: "visit", label: "来店売上", color: "var(--chart-1)" },
  { key: "no_show", label: "無断キャンセル分", color: "var(--chart-2)" },
  { key: "expired", label: "期限切れ分", color: "var(--chart-3)" },
] as const;

type BarShape = { x?: number; y?: number; width?: number; height?: number; fill?: string; payload?: Record<string, number> };

/** 積み上げのいちばん上の区間だけ角を丸める（値が 0 の系列は飛ばす） */
function stackedShape(key: string) {
  return function Shape({ x = 0, y = 0, width = 0, height = 0, fill, payload }: BarShape) {
    if (height <= 0) return <g />;
    const top = [...SERIES].reverse().find((s) => (payload?.[s.key] ?? 0) > 0)?.key;
    const r = top === key ? Math.min(4, width / 2, height) : 0;
    const d = `M${x},${y + height}V${y + r}Q${x},${y} ${x + r},${y}H${x + width - r}Q${x + width},${y} ${x + width},${y + r}V${y + height}Z`;
    return <path d={d} fill={fill} stroke="var(--surface)" strokeWidth={1} />;
  };
}

const shapes = SERIES.map((s) => stackedShape(s.key));

function Change({ value }: { value: number | null }) {
  if (value === null) return <span className="text-muted text-xs">前の期間の実績なし</span>;
  const up = value >= 0;
  return (
    <span className={cx("inline-flex items-center gap-1 text-xs font-medium", up ? "text-brand" : "text-danger")}>
      {up ? <TrendingUp className="size-3.5" /> : <TrendingDown className="size-3.5" />}
      前の期間比 {percent(value)}
    </span>
  );
}

function ChartTooltip({ active, payload, label }: { active?: boolean; payload?: { dataKey: string; value: number }[]; label?: string }) {
  if (!active || !payload?.length || !label) return null;
  const total = payload.reduce((s, p) => s + p.value, 0);
  return (
    <div className="bg-surface border-line rounded-xl border px-3 py-2 text-xs shadow-[var(--shadow-pop)]">
      <p className="mb-1 font-medium">{shortDate(label)}</p>
      {SERIES.map((s) => {
        const v = payload.find((p) => p.dataKey === s.key)?.value ?? 0;
        if (!v && s.key !== "visit") return null;
        return (
          <p key={s.key} className="flex items-center gap-2">
            <span className="size-2 rounded-full" style={{ background: s.color }} />
            <span className="text-muted">{s.label}</span>
            <span className="tabular text-ink ml-auto pl-3">{yen(v)}</span>
          </p>
        );
      })}
      <p className="border-line text-ink tabular mt-1 flex justify-between border-t pt-1 font-medium">
        <span>合計</span>
        <span>{yen(total)}</span>
      </p>
    </div>
  );
}

function BreakdownTable({ title, rows, previous, total }: { title: string; rows: (Breakdown & { plans?: Breakdown[] })[]; previous: Breakdown[]; total: number }) {
  const prev = new Map(previous.map((p) => [p.name, p.amount]));
  return (
    <Card>
      <CardHeader title={title} />
      {rows.length === 0 ? (
        <p className="text-muted px-5 pb-5 text-sm">この期間の来店はありません</p>
      ) : (
        <div className="overflow-x-auto px-2 pb-3">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-muted text-left text-xs">
                <th className="px-3 py-2 font-medium">名前</th>
                <th className="px-3 py-2 text-right font-medium">件数</th>
                <th className="px-3 py-2 text-right font-medium">金額</th>
                <th className="px-3 py-2 text-right font-medium">前の期間</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const share = total ? r.amount / total : 0;
                const before = prev.get(r.name);
                return (
                  <tr key={r.name} className="border-line border-t">
                    <td className="px-3 py-2.5">
                      <p className="font-medium">{r.name}</p>
                      <div className="bg-surface-2 mt-1.5 h-1 w-full max-w-48 overflow-hidden rounded-full" aria-hidden>
                        <div className="h-full rounded-full" style={{ width: `${share * 100}%`, background: "var(--chart-1)" }} />
                      </div>
                      {r.plans && r.plans.length > 1 ? <p className="text-muted mt-1 text-xs">{r.plans.map((p) => `${p.name} ${p.count}`).join("・")}</p> : null}
                    </td>
                    <td className="tabular px-3 py-2.5 text-right">{num(r.count)}</td>
                    <td className="tabular px-3 py-2.5 text-right font-medium">{yen(r.amount)}</td>
                    <td className="tabular text-muted px-3 py-2.5 text-right">{before === undefined ? "—" : yen(before)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function AiComment({ storeId, from, to }: { storeId: string; from: string; to: string }) {
  const make = useMutation({
    mutationFn: () => api<{ comment: string; source: Source; rate_limited?: boolean }>("/ai/report-comment", { json: { store_id: storeId, from, to } }),
  });
  const { reset } = make;
  useEffect(() => reset(), [storeId, from, to, reset]);
  return (
    <Card className="border-ai-line bg-ai-soft p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="bg-ai text-surface grid size-8 place-items-center rounded-[10px]">
            <Sparkles className="size-4" />
          </span>
          <div>
            <p className="text-sm font-semibold">Tsuzuri のひとこと解説</p>
            <p className="text-muted text-xs">数字は集計結果そのまま。読み方だけを短くまとめます</p>
          </div>
        </div>
        <Button variant="ai" onClick={() => make.mutate()} loading={make.isPending}>
          {make.data ? "作り直す" : "解説してもらう"}
        </Button>
      </div>
      {make.data ? (
        <div className="mt-4">
          <p className="text-[14px] leading-relaxed whitespace-pre-wrap">{make.data.comment}</p>
          <div className="mt-2">
            <AiLabel source={make.data.source} />
          </div>
        </div>
      ) : null}
      <div className="mt-2">
        <ErrorNote error={make.error} />
      </div>
    </Card>
  );
}

export default function ReportsPage() {
  const storeId = useStoreId();
  const [preset, setPreset] = useState<Preset>("this_month");
  const [custom, setCustom] = useState(rangeOf("last_30"));
  const [view, setView] = useState<"chart" | "table">("chart");
  const range = preset === "custom" ? custom : rangeOf(preset);
  const { data, isPending, error } = useQuery({
    queryKey: ["reports", storeId, range.from, range.to],
    queryFn: () => api<SalesReport>(`/reports/sales${qs({ store_id: storeId, from: range.from, to: range.to })}`),
    enabled: range.from <= range.to,
  });

  return (
    <div className="animate-in">
      <PageHeader title="売上レポート" description="来店で消化したチケットの金額を売上として集計します。購入時点では前受金です。" />
      <div className="mb-5 flex flex-wrap items-end gap-3">
        <Segmented
          label="期間"
          value={preset}
          onChange={setPreset}
          items={[
            { value: "this_month", label: "今月" },
            { value: "last_month", label: "先月" },
            { value: "last_30", label: "直近30日" },
            { value: "custom", label: "期間を指定" },
          ]}
        />
        {preset === "custom" ? (
          <div className="flex items-center gap-2">
            <Input type="date" value={custom.from} max={custom.to} onChange={(e) => setCustom({ ...custom, from: e.target.value })} aria-label="開始日" className="w-40" />
            <span className="text-muted">〜</span>
            <Input type="date" value={custom.to} min={custom.from} max={todayIso()} onChange={(e) => setCustom({ ...custom, to: e.target.value })} aria-label="終了日" className="w-40" />
          </div>
        ) : (
          <p className="text-muted tabular pb-2 text-[13px]">
            {shortDate(range.from)} 〜 {shortDate(range.to)}
          </p>
        )}
      </div>
      <ErrorNote error={error} />
      {isPending || !data ? (
        <div className="grid gap-3 md:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
          <Skeleton className="h-72 md:col-span-4" />
        </div>
      ) : (
        <div className="flex flex-col gap-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Card className="p-4">
              <p className="text-muted text-[13px]">売上合計</p>
              <p className="tabular mt-1 text-[26px] leading-none font-semibold tracking-tight">{yen(data.total)}</p>
              <div className="mt-2">
                <Change value={data.change.total} />
              </div>
            </Card>
            <Card className="p-4">
              <p className="text-muted text-[13px]">来店数</p>
              <p className="tabular mt-1 text-[26px] leading-none font-semibold tracking-tight">{num(data.visit_count)}件</p>
              <div className="mt-2">
                <Change value={data.change.visit_count} />
              </div>
            </Card>
            <Card className="p-4">
              <p className="text-muted text-[13px]">客単価（1 回あたり）</p>
              <p className="tabular mt-1 text-[26px] leading-none font-semibold tracking-tight">{data.visit_count ? yen(Math.round(data.visit_sales / data.visit_count)) : "—"}</p>
              <p className="text-muted mt-2 text-xs">来店売上 ÷ 来店数</p>
            </Card>
            <Card className="p-4">
              <p className="text-muted text-[13px]">前受金の残高（現在）</p>
              <p className="tabular mt-1 text-[26px] leading-none font-semibold tracking-tight">{yen(data.deferred_balance)}</p>
              <p className="text-muted mt-2 text-xs">まだ使われていないチケット分</p>
            </Card>
          </div>

          <AiComment storeId={storeId} from={range.from} to={range.to} />

          <Card>
            <CardHeader
              title="日別の売上"
              description={`来店売上 ${yen(data.visit_sales)}・無断キャンセル分 ${yen(data.no_show_revenue)}・期限切れ分 ${yen(data.expired_revenue)}`}
              action={
                <Segmented
                  label="表示"
                  value={view}
                  onChange={setView}
                  items={[
                    { value: "chart", label: <BarChart3 className="size-4" aria-label="グラフ" /> },
                    { value: "table", label: <Table2 className="size-4" aria-label="表" /> },
                  ]}
                />
              }
            />
            <div className="px-5 pb-5">
              <ul className="text-muted mb-3 flex flex-wrap gap-4 text-xs" aria-label="凡例">
                {SERIES.map((s) => (
                  <li key={s.key} className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-sm" style={{ background: s.color }} />
                    {s.label}
                  </li>
                ))}
              </ul>
              {data.total === 0 ? (
                <Empty icon={<BarChart3 className="size-5" />} title="この期間の売上はありません" />
              ) : view === "chart" ? (
                <div className="h-72" role="img" aria-label={`日別の売上グラフ。合計 ${yen(data.total)}`}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.daily} margin={{ top: 8, right: 4, left: 4, bottom: 0 }} barCategoryGap={data.daily.length > 40 ? 1 : "22%"}>
                      <CartesianGrid vertical={false} stroke="var(--line)" />
                      <XAxis dataKey="date" tickFormatter={(d: string) => `${Number(d.slice(8))}`} tick={{ fontSize: 11, fill: "var(--muted)" }} tickLine={false} axisLine={{ stroke: "var(--line)" }} interval="preserveStartEnd" minTickGap={8} />
                      <YAxis tickFormatter={(v: number) => (v >= 10000 ? `${v / 10000}万` : `${v}`)} tick={{ fontSize: 11, fill: "var(--muted)" }} tickLine={false} axisLine={false} width={44} />
                      <Tooltip content={<ChartTooltip />} cursor={{ fill: "var(--surface-2)" }} />
                      {SERIES.map((s, i) => (
                        <Bar key={s.key} dataKey={s.key} stackId="sales" fill={s.color} shape={shapes[i]} isAnimationActive={false} />
                      ))}
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="max-h-80 overflow-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-surface sticky top-0">
                      <tr className="text-muted text-left text-xs">
                        <th className="px-3 py-2 font-medium">日付</th>
                        {SERIES.map((s) => (
                          <th key={s.key} className="px-3 py-2 text-right font-medium">
                            {s.label}
                          </th>
                        ))}
                        <th className="px-3 py-2 text-right font-medium">合計</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.daily.map((d) => (
                        <tr key={d.date} className="border-line tabular border-t">
                          <td className="px-3 py-2">{shortDate(d.date)}</td>
                          <td className="px-3 py-2 text-right">{yen(d.visit)}</td>
                          <td className="px-3 py-2 text-right">{yen(d.no_show)}</td>
                          <td className="px-3 py-2 text-right">{yen(d.expired)}</td>
                          <td className="px-3 py-2 text-right font-medium">{yen(d.visit + d.no_show + d.expired)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </Card>

          <div className="grid gap-5 xl:grid-cols-2">
            <BreakdownTable title="プラン別" rows={data.by_plan} previous={data.previous_by_plan} total={data.visit_sales} />
            <BreakdownTable title="担当別" rows={data.by_staff} previous={data.previous_by_staff} total={data.visit_sales} />
          </div>
        </div>
      )}
    </div>
  );
}
