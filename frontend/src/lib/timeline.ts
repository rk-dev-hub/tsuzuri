/** タイムラインの座標と時刻の変換（Vitest で確認する純粋関数）。 */

export const SNAP = 15;

export function snap(minutes: number, step = SNAP): number {
  return Math.round(minutes / step) * step;
}

export function toX(minutes: number, startMinutes: number, pxPerMin: number): number {
  return (minutes - startMinutes) * pxPerMin;
}

export function toMinutes(x: number, startMinutes: number, pxPerMin: number, step = SNAP): number {
  return snap(startMinutes + x / pxPerMin, step);
}

/** 表示範囲: 店舗の営業時間とシフトと予約をすべて含む 1 時間単位の範囲（なければ 9〜21 時） */
export function visibleRange(windows: [number, number][], fallback: [number, number] = [9 * 60, 21 * 60]): [number, number] {
  if (!windows.length) return fallback;
  const start = Math.min(...windows.map((w) => w[0]));
  const end = Math.max(...windows.map((w) => w[1]));
  return [Math.max(0, Math.floor(start / 60) * 60), Math.min(24 * 60, Math.ceil(end / 60) * 60)];
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
