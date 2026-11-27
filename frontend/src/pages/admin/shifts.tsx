import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CalendarClock } from "lucide-react";
import { useState } from "react";
import { Button, Card, Dialog, Empty, ErrorNote, PageHeader, Skeleton, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { WEEKDAY_KEYS, WEEKDAY_LABEL, WeeklyHoursEditor, fullWeek } from "@/features/hours";
import { api } from "@/lib/api";
import { useStaffList } from "@/lib/queries";
import { useStore } from "@/lib/store";
import type { StaffUser, WeeklyHours } from "@/lib/types";

function ShiftDialog({ user, fallback, onClose }: { user: StaffUser | null; fallback: { open: string; close: string }; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const [value, setValue] = useState<WeeklyHours>({});
  const [lastId, setLastId] = useState<string | null>(null);
  if ((user?.id ?? null) !== lastId) {
    setLastId(user?.id ?? null);
    setValue(fullWeek(user?.weekly_shift));
  }
  const save = useMutation({
    mutationFn: () => api(`/users/${user!.id}/weekly-shift`, { method: "PUT", json: value }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["users"] });
      void client.invalidateQueries({ queryKey: ["day-summary"] });
      toast.success("勤務パターンを保存しました");
      onClose();
    },
  });
  return (
    <Dialog
      open={!!user}
      onClose={onClose}
      title={user ? `${user.name} さんの勤務パターン` : ""}
      description="毎週の基本の勤務時間です。予約の受付と空き枠の計算に使います"
      footer={
        <>
          <Button onClick={onClose}>やめる</Button>
          <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending}>
            保存
          </Button>
        </>
      }
    >
      <WeeklyHoursEditor value={value} onChange={setValue} fallback={fallback} />
      <div className="mt-3">
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}

export default function ShiftsPage() {
  const { store } = useStore();
  const { data, isPending } = useStaffList(store?.id ?? null);
  const [editing, setEditing] = useState<StaffUser | null>(null);
  const hours = store?.business_hours ?? {};
  const fallback = Object.values(hours).find(Boolean) ?? { open: "10:00", close: "19:00" };
  return (
    <div className="animate-in">
      <PageHeader title="シフト" description={`${store?.name ?? ""} の毎週の勤務パターンです。行をクリックして編集します。`} />
      {isPending ? (
        <Skeleton className="h-64" />
      ) : !data?.length ? (
        <Empty icon={<CalendarClock className="size-5" />} title="この店舗のスタッフがいません" />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-sm">
            <thead>
              <tr className="text-muted border-line border-b text-xs">
                <th className="px-5 py-3 text-left font-medium">スタッフ</th>
                {WEEKDAY_KEYS.map((d) => (
                  <th key={d} className={cx("px-2 py-3 font-medium", d === "sun" && "text-danger", d === "sat" && "text-web")}>
                    {WEEKDAY_LABEL[d]}
                    <span className="text-faint block text-[10px] font-normal">{hours[d] ? `${hours[d]!.open}-${hours[d]!.close}` : "定休"}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.map((u) => (
                <tr key={u.id} onClick={() => setEditing(u)} className="border-line hover:bg-surface-2 cursor-pointer border-b last:border-0">
                  <td className="px-5 py-3">
                    <button className="font-medium hover:underline" onClick={() => setEditing(u)}>
                      {u.name}
                    </button>
                  </td>
                  {WEEKDAY_KEYS.map((d) => {
                    const s = u.weekly_shift?.[d];
                    return (
                      <td key={d} className="px-1.5 py-2 text-center">
                        {s ? (
                          <span className="bg-brand-soft text-brand-strong tabular inline-block rounded-lg px-2 py-1.5 text-xs leading-tight font-medium">
                            {s.open}
                            <br />
                            {s.close}
                          </span>
                        ) : (
                          <span className="text-faint text-xs">休み</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <ShiftDialog user={editing} fallback={fallback} onClose={() => setEditing(null)} />
    </div>
  );
}
