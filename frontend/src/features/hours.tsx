import { Input, Switch } from "@/components/ui";
import type { WeeklyHours, Weekday } from "@/lib/types";

export const WEEKDAY_KEYS: Weekday[] = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
export const WEEKDAY_LABEL: Record<Weekday, string> = { mon: "月", tue: "火", wed: "水", thu: "木", fri: "金", sat: "土", sun: "日" };

/** 曜日ごとの開始・終了（営業時間とシフトで共用）。null は休み。 */
export function WeeklyHoursEditor({ value, onChange, offLabel = "休み", fallback = { open: "10:00", close: "19:00" } }: { value: WeeklyHours; onChange: (v: WeeklyHours) => void; offLabel?: string; fallback?: { open: string; close: string } }) {
  return (
    <div className="flex flex-col gap-1.5">
      {WEEKDAY_KEYS.map((day) => {
        const hours = value[day] ?? null;
        return (
          <div key={day} className="flex flex-wrap items-center gap-3 py-1">
            <span className={`w-6 text-sm font-medium ${day === "sun" ? "text-danger" : day === "sat" ? "text-web" : ""}`}>{WEEKDAY_LABEL[day]}</span>
            <Switch checked={!!hours} onChange={(on) => onChange({ ...value, [day]: on ? fallback : null })} label={`${WEEKDAY_LABEL[day]}曜日`} />
            {hours ? (
              <div className="flex items-center gap-2">
                <Input type="time" step={300} value={hours.open} onChange={(e) => onChange({ ...value, [day]: { ...hours, open: e.target.value } })} className="h-9 w-32" aria-label={`${WEEKDAY_LABEL[day]}曜日の開始`} />
                <span className="text-muted">〜</span>
                <Input type="time" step={300} value={hours.close} onChange={(e) => onChange({ ...value, [day]: { ...hours, close: e.target.value } })} className="h-9 w-32" aria-label={`${WEEKDAY_LABEL[day]}曜日の終了`} />
              </div>
            ) : (
              <span className="text-muted text-sm">{offLabel}</span>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function fullWeek(value: WeeklyHours | null | undefined): WeeklyHours {
  return Object.fromEntries(WEEKDAY_KEYS.map((d) => [d, value?.[d] ?? null])) as WeeklyHours;
}
