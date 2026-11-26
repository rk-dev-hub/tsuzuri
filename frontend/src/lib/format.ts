/** 表示用の書式。日時はすべて JST で扱う。 */

const TZ = "Asia/Tokyo";
const yenFormat = new Intl.NumberFormat("ja-JP");

export function yen(value: number | null | undefined): string {
  return `${yenFormat.format(value ?? 0)}円`;
}

export function num(value: number | null | undefined): string {
  return yenFormat.format(value ?? 0);
}

export function percent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${value > 0 ? "+" : ""}${value.toFixed(1)}%`;
}

const parts = (date: Date) => {
  const map: Record<string, string> = {};
  for (const p of new Intl.DateTimeFormat("ja-JP", {
    timeZone: TZ,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    weekday: "short",
    hourCycle: "h23",
  }).formatToParts(date)) {
    map[p.type] = p.value;
  }
  return map;
};

/** JST の YYYY-MM-DD */
export function isoDate(date: Date = new Date()): string {
  const p = parts(date);
  return `${p.year}-${p.month}-${p.day}`;
}

export function todayIso(): string {
  return isoDate(new Date());
}

export function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d + days));
  return date.toISOString().slice(0, 10);
}

export function daysBetween(fromIso: string, toIso: string): number {
  const a = Date.parse(`${fromIso}T00:00:00Z`);
  const b = Date.parse(`${toIso}T00:00:00Z`);
  return Math.round((b - a) / 86_400_000);
}

const WEEKDAYS = ["日", "月", "火", "水", "木", "金", "土"];

export function weekdayOf(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
}

/** 2026年11月27日(金) */
export function longDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${y}年${m}月${d}日(${weekdayOf(iso)})`;
}

/** 11/27(金) */
export function shortDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const day = iso.slice(0, 10);
  const [, m, d] = day.split("-").map(Number);
  return `${m}/${d}(${weekdayOf(day)})`;
}

export function time(value: string | Date): string {
  const p = parts(typeof value === "string" ? new Date(value) : value);
  return `${p.hour}:${p.minute}`;
}

export function dateOf(value: string): string {
  return isoDate(new Date(value));
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return "—";
  return `${shortDate(dateOf(value))} ${time(value)}`;
}

/** JST の日付と HH:MM から ISO 文字列（+09:00） */
export function jstIso(dateIso: string, hhmm: string): string {
  return `${dateIso}T${hhmm}:00+09:00`;
}

/** JST の 0 時からの分 */
export function minutesOfDay(value: string | Date): number {
  const p = parts(typeof value === "string" ? new Date(value) : value);
  return Number(p.hour) * 60 + Number(p.minute);
}

export function hhmm(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export function relativeDays(iso: string | null | undefined, today = todayIso()): string {
  if (!iso) return "—";
  const diff = daysBetween(iso.slice(0, 10), today);
  if (diff === 0) return "今日";
  if (diff === 1) return "昨日";
  if (diff > 0) return `${diff}日前`;
  if (diff === -1) return "明日";
  return `${-diff}日後`;
}

export function ageOf(birth: string | null | undefined, today = todayIso()): number | null {
  if (!birth) return null;
  const [by, bm, bd] = birth.split("-").map(Number);
  const [ty, tm, td] = today.split("-").map(Number);
  return ty - by - (tm < bm || (tm === bm && td < bd) ? 1 : 0);
}
