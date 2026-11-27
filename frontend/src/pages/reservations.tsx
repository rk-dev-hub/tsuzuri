import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Globe, Lock, Plus, ShieldAlert } from "lucide-react";
import { type PointerEvent as ReactPointerEvent, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { Badge, Button, Card, Empty, Input, PageHeader, Segmented, Skeleton, Switch, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { ReservationDialog, type ReservationDraft, ReservationFormDialog, SourceBadge, StatusBadge } from "@/features/reservation";
import { ApiError, api, qs } from "@/lib/api";
import { addDays, hhmm, jstIso, longDate, minutesOfDay, time, todayIso } from "@/lib/format";
import { useStore } from "@/lib/store";
import { clamp, snap, toMinutes, toX, visibleRange } from "@/lib/timeline";
import type { DaySummary, Reservation } from "@/lib/types";

const PX = 2.2; // 1 分あたりの幅
const ROW = 68;
const NAME_W = 148;

type Drag = { id: string; startX: number; startY: number; dx: number; dy: number; mode: "move" | "resize"; moved: boolean };

const BLOCK: Record<Reservation["status"], string> = {
  confirmed: "bg-brand-soft border-brand/40 text-ink",
  completed: "bg-surface-2 border-line text-muted",
  cancelled: "bg-transparent border-dashed border-line text-faint line-through",
  no_show: "bg-danger-soft border-danger/30 text-danger",
};

export default function ReservationsPage() {
  const { storeId, store } = useStore();
  const toast = useToast();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const date = params.get("date") ?? todayIso();
  const setDate = (value: string) => setParams((p) => (p.set("date", value), p), { replace: true });
  const [view, setView] = useState<"grid" | "list">(() => (window.innerWidth < 768 ? "list" : "grid"));
  const [showCancelled, setShowCancelled] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState<ReservationDraft | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 60_000);
    return () => clearInterval(timer);
  }, []);

  const reservations = useQuery({
    queryKey: ["reservations", storeId, date],
    queryFn: () => api<Reservation[]>(`/reservations${qs({ store_id: storeId, date })}`),
    enabled: !!storeId,
  });
  const summary = useQuery({
    queryKey: ["day-summary", storeId, date],
    queryFn: () => api<DaySummary>(`/reservations/day-summary${qs({ store_id: storeId, date })}`),
    enabled: !!storeId,
  });
  const list = (reservations.data ?? []).filter((r) => showCancelled || r.status !== "cancelled");
  const staff = useMemo(() => {
    const rows = summary.data?.staff ?? [];
    return [...rows].sort((a, b) => Number(a.off) - Number(b.off));
  }, [summary.data]);

  const [startMin, endMin] = useMemo(() => {
    const windows: [number, number][] = [];
    const s = summary.data;
    if (s?.store_hours) windows.push([minutesOfDay(s.store_hours.start), minutesOfDay(s.store_hours.end)]);
    for (const m of s?.staff ?? []) if (m.shift) windows.push([minutesOfDay(m.shift.start), minutesOfDay(m.shift.end)]);
    for (const r of list) windows.push([minutesOfDay(r.start_at), minutesOfDay(r.end_at)]);
    return visibleRange(windows);
  }, [summary.data, list]);
  const width = (endMin - startMin) * PX;
  const hours = Array.from({ length: (endMin - startMin) / 60 + 1 }, (_, i) => startMin + i * 60);
  const locked = summary.data?.closed ?? false;
  const nowMin = todayIso() === date ? minutesOfDay(now) : null;

  const move = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) => api<Reservation>(`/reservations/${id}`, { method: "PATCH", json: body }),
    onMutate: async ({ id, body }) => {
      const key = ["reservations", storeId, date];
      await client.cancelQueries({ queryKey: key });
      const previous = client.getQueryData<Reservation[]>(key);
      client.setQueryData<Reservation[]>(key, (rows) =>
        rows?.map((r) => (r.id === id ? { ...r, ...(body.start_at ? { start_at: body.start_at as string } : {}), ...(body.end_at ? { end_at: body.end_at as string } : {}), ...(body.staff_id ? { staff_id: body.staff_id as string } : {}) } : r)),
      );
      return { previous };
    },
    onError: (error, _vars, context) => {
      client.setQueryData(["reservations", storeId, date], context?.previous);
      toast.error(error instanceof ApiError ? `${error.message}（元の位置に戻しました）` : error);
    },
    onSuccess: () => toast.success("予約を動かしました"),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["reservations"] });
      void client.invalidateQueries({ queryKey: ["day-summary"] });
      void client.invalidateQueries({ queryKey: ["reservation"] });
      void client.invalidateQueries({ queryKey: ["briefing"] });
    },
  });

  const gridRef = useRef<HTMLDivElement>(null);
  const onBlockDown = (event: ReactPointerEvent, r: Reservation, mode: Drag["mode"]) => {
    event.stopPropagation();
    if (r.status !== "confirmed" || locked) {
      if (mode === "move") setOpen(r.id);
      return;
    }
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    setDrag({ id: r.id, startX: event.clientX, startY: event.clientY, dx: 0, dy: 0, mode, moved: false });
  };
  const onBlockMoveEvt = (event: ReactPointerEvent) => {
    if (!drag) return;
    const dx = event.clientX - drag.startX;
    const dy = event.clientY - drag.startY;
    setDrag({ ...drag, dx, dy, moved: drag.moved || Math.abs(dx) > 4 || Math.abs(dy) > 4 });
  };
  const onBlockUp = (r: Reservation) => {
    if (!drag) return;
    const current = drag;
    setDrag(null);
    if (!current.moved) {
      if (current.mode === "move") setOpen(r.id);
      return;
    }
    const minutes = snap(current.dx / PX);
    if (current.mode === "resize") {
      const end = minutesOfDay(r.end_at) + minutes;
      if (end <= minutesOfDay(r.start_at)) return;
      move.mutate({ id: r.id, body: { end_at: jstIso(date, hhmm(end)) } });
      return;
    }
    const rowIndex = staff.findIndex((s) => s.id === r.staff_id);
    const targetRow = clamp(rowIndex + Math.round(current.dy / ROW), 0, staff.length - 1);
    const start = minutesOfDay(r.start_at) + minutes;
    const body: Record<string, unknown> = {};
    if (minutes !== 0) body.start_at = jstIso(date, hhmm(start));
    if (staff[targetRow] && staff[targetRow].id !== r.staff_id) body.staff_id = staff[targetRow].id;
    if (Object.keys(body).length) move.mutate({ id: r.id, body });
  };
  const onRowClick = (event: React.MouseEvent, staffId: string) => {
    if (locked || summary.data?.past) return;
    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const minutes = toMinutes(event.clientX - rect.left, startMin, PX, 15);
    setDraft({ staffId, date, time: hhmm(clamp(minutes, startMin, endMin - 15)) });
  };

  return (
    <div className="animate-in">
      <PageHeader
        title="予約"
        description={store ? `${store.name}・${longDate(date)}` : undefined}
        actions={
          <>
            <Segmented label="表示" value={view} onChange={setView} items={[{ value: "grid", label: "タイムライン" }, { value: "list", label: "リスト" }]} />
            <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setDraft({ date })} disabled={locked}>
              予約を追加
            </Button>
          </>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-1">
          <Button size="icon" aria-label="前の日" onClick={() => setDate(addDays(date, -1))}>
            <ChevronLeft className="size-4" />
          </Button>
          <Button onClick={() => setDate(todayIso())} disabled={date === todayIso()}>
            今日
          </Button>
          <Button size="icon" aria-label="次の日" onClick={() => setDate(addDays(date, 1))}>
            <ChevronRight className="size-4" />
          </Button>
        </div>
        <Input type="date" value={date} onChange={(e) => e.target.value && setDate(e.target.value)} className="w-40" aria-label="日付" />
        <div className="ml-auto flex flex-wrap items-center gap-3">
          {summary.data?.holiday ? <Badge tone="muted">定休日</Badge> : null}
          {locked ? <Badge tone="neutral" icon={<Lock className="size-3" />}>営業終了済み（変更できません）</Badge> : null}
          <Switch checked={showCancelled} onChange={setShowCancelled} label="キャンセルも表示" />
        </div>
      </div>

      {summary.data ? (
        <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-[repeat(auto-fill,minmax(180px,1fr))]">
          <Card className="px-4 py-3">
            <p className="text-muted text-xs">予約</p>
            <p className="tabular text-xl font-semibold">{summary.data.reservation_count}件</p>
          </Card>
          {staff.filter((s) => !s.off).map((s) => {
            const rate = s.available_minutes ? Math.round((s.booked_minutes / s.available_minutes) * 100) : 0;
            return (
              <Card key={s.id} className="px-4 py-3">
                <p className="text-muted flex justify-between text-xs">
                  <span className="truncate">{s.name}</span>
                  <span className="tabular">{rate}%</span>
                </p>
                <div className="bg-surface-2 mt-2 h-1.5 overflow-hidden rounded-full" role="meter" aria-valuenow={rate} aria-valuemin={0} aria-valuemax={100} aria-label={`${s.name}の稼働率`}>
                  <div className="brand-fill h-full rounded-full" style={{ width: `${Math.min(rate, 100)}%` }} />
                </div>
                <p className="text-muted tabular mt-1.5 text-[11px]">
                  {Math.round(s.booked_minutes / 6) / 10} / {Math.round((s.available_minutes ?? 0) / 6) / 10} 時間
                </p>
              </Card>
            );
          })}
        </div>
      ) : null}

      {reservations.isPending || summary.isPending ? (
        <Skeleton className="h-80 rounded-[14px]" />
      ) : view === "grid" ? (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto" ref={gridRef}>
            <div style={{ width: NAME_W + width + 16 }} className="relative select-none">
              <div className="border-line bg-surface sticky top-0 z-10 flex border-b" style={{ height: 34 }}>
                <div className="bg-surface border-line sticky left-0 z-20 border-r" style={{ width: NAME_W }} />
                <div className="relative" style={{ width }}>
                  {hours.map((m, i) => (
                    <span key={m} className={cx("text-muted tabular absolute top-2 text-[11px]", i === 0 ? "pl-1.5" : "-translate-x-1/2")} style={{ left: toX(m, startMin, PX) }}>
                      {m / 60}:00
                    </span>
                  ))}
                </div>
              </div>
              {staff.length === 0 ? <Empty title="この店舗のスタッフがいません" /> : null}
              {staff.map((s) => {
                const rows = list.filter((r) => r.staff_id === s.id);
                const shift = s.shift ? [minutesOfDay(s.shift.start), minutesOfDay(s.shift.end)] : null;
                return (
                  <div key={s.id} className="border-line flex border-b last:border-b-0" style={{ height: ROW }}>
                    <div className="bg-surface border-line sticky left-0 z-10 flex flex-col justify-center border-r px-4" style={{ width: NAME_W }}>
                      <span className="truncate text-[13.5px] font-medium">{s.name}</span>
                      <span className="text-muted tabular text-[11px]">{s.shift ? `${time(s.shift.start)}–${time(s.shift.end)}` : "休み"}</span>
                    </div>
                    <div
                      className={cx("relative", !shift && "hatch", !locked && !summary.data?.past && "cursor-copy")}
                      style={{ width }}
                      onClick={(e) => onRowClick(e, s.id)}
                      role="presentation"
                    >
                      {hours.map((m) => (
                        <span key={m} className="bg-line absolute top-0 bottom-0 w-px" style={{ left: toX(m, startMin, PX) }} />
                      ))}
                      {shift ? (
                        <>
                          <span className="hatch absolute inset-y-0" style={{ left: 0, width: Math.max(0, toX(shift[0], startMin, PX)) }} />
                          <span className="hatch absolute inset-y-0 right-0" style={{ left: toX(shift[1], startMin, PX) }} />
                        </>
                      ) : null}
                      {rows.map((r) => {
                        const left = toX(minutesOfDay(r.start_at), startMin, PX);
                        const w = Math.max(28, toX(minutesOfDay(r.end_at), startMin, PX) - left);
                        const active = drag?.id === r.id;
                        const shiftX = active && drag?.mode === "move" ? drag.dx : 0;
                        const shiftY = active && drag?.mode === "move" ? drag.dy : 0;
                        const extra = active && drag?.mode === "resize" ? drag.dx : 0;
                        return (
                          <div
                            key={r.id}
                            role="button"
                            tabIndex={0}
                            aria-label={`${time(r.start_at)} ${r.customer_name} ${r.plan_name}`}
                            onKeyDown={(e) => e.key === "Enter" && setOpen(r.id)}
                            onClick={(e) => e.stopPropagation()}
                            onPointerDown={(e) => onBlockDown(e, r, "move")}
                            onPointerMove={onBlockMoveEvt}
                            onPointerUp={() => onBlockUp(r)}
                            className={cx(
                              "absolute top-1.5 bottom-1.5 flex touch-none flex-col justify-center overflow-hidden rounded-[10px] border px-2.5 text-left shadow-sm transition-shadow",
                              BLOCK[r.status],
                              r.status === "confirmed" && !locked ? "cursor-grab hover:shadow-md" : "cursor-pointer",
                              active && "z-20 cursor-grabbing shadow-lg ring-2 ring-[var(--brand)]",
                            )}
                            style={{ left, width: w + extra, transform: `translate(${shiftX}px, ${shiftY}px)` }}
                          >
                            <span className="flex items-center gap-1 truncate text-[12.5px] font-semibold">
                              {r.customer_has_caution ? <ShieldAlert className="text-danger size-3.5 shrink-0" aria-label="注意事項あり" /> : null}
                              {r.source === "web" ? <Globe className="text-web size-3 shrink-0" aria-label="Web 予約" /> : null}
                              <span className="truncate">{r.customer_name}</span>
                            </span>
                            <span className="text-muted tabular truncate text-[11px]">
                              {time(r.start_at)}–{time(r.end_at)} {r.plan_name}
                            </span>
                            {r.status === "confirmed" && !locked ? (
                              <span
                                className="absolute inset-y-0 right-0 w-2 cursor-ew-resize"
                                onPointerDown={(e) => onBlockDown(e, r, "resize")}
                                aria-hidden
                              />
                            ) : null}
                          </div>
                        );
                      })}
                      {nowMin !== null && nowMin >= startMin && nowMin <= endMin ? (
                        <span className="bg-danger pointer-events-none absolute top-0 bottom-0 z-10 w-0.5" style={{ left: toX(nowMin, startMin, PX) }} aria-hidden />
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
          <p className="text-muted border-line border-t px-4 py-2.5 text-xs">
            空いているところを押すと予約を追加できます。予約はドラッグで時間・担当を、右端で終了時刻を変えられます（詳細画面からも変更できます）。
          </p>
        </Card>
      ) : (
        <Card>
          {list.length === 0 ? (
            <Empty title="この日の予約はありません" />
          ) : (
            <ul className="divide-line divide-y">
              {list.map((r) => (
                <li key={r.id}>
                  <button onClick={() => setOpen(r.id)} className="hover:bg-surface-2 flex w-full items-center gap-3 px-4 py-3 text-left">
                    <span className="tabular w-12 text-sm font-semibold">{time(r.start_at)}</span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-1.5 font-medium">
                        {r.customer_name}
                        {r.customer_has_caution ? <ShieldAlert className="text-danger size-3.5" aria-label="注意事項あり" /> : null}
                      </span>
                      <span className="text-muted block truncate text-xs">
                        {r.plan_name}・{r.staff_name}
                      </span>
                    </span>
                    <SourceBadge source={r.source} />
                    <StatusBadge status={r.status} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      <ReservationDialog
        reservationId={open}
        onClose={() => setOpen(null)}
        onEdit={(r) => {
          setOpen(null);
          setDraft({ id: r.id, customer: { id: r.customer_id, name: r.customer_name }, staffId: r.staff_id, date: r.start_at.slice(0, 10), time: time(r.start_at), ticketId: r.customer_ticket_id, notes: r.notes });
        }}
      />
      {storeId ? <ReservationFormDialog storeId={storeId} draft={draft} onClose={() => setDraft(null)} onSaved={(r) => r.start_at.slice(0, 10) !== date && setDate(r.start_at.slice(0, 10))} /> : null}
    </div>
  );
}
