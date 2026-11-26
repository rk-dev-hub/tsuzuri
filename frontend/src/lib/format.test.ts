import { describe, expect, it } from "vitest";
import { addDays, ageOf, daysBetween, hhmm, isoDate, minutesOfDay, percent, relativeDays, shortDate, time, yen } from "./format";

describe("format", () => {
  it("formats yen and percent", () => {
    expect(yen(128000)).toBe("128,000円");
    expect(percent(12.345)).toBe("+12.3%");
    expect(percent(-3)).toBe("-3.0%");
    expect(percent(null)).toBe("—");
  });
  it("uses JST for dates and times", () => {
    expect(isoDate(new Date("2026-11-26T15:30:00Z"))).toBe("2026-11-27");
    expect(time("2026-11-26T15:30:00Z")).toBe("00:30");
    expect(minutesOfDay("2026-11-27T10:15:00+09:00")).toBe(615);
    expect(hhmm(615)).toBe("10:15");
  });
  it("handles day arithmetic across months", () => {
    expect(addDays("2026-11-30", 1)).toBe("2026-12-01");
    expect(daysBetween("2026-11-01", "2026-12-01")).toBe(30);
    expect(shortDate("2026-11-27")).toBe("11/27(金)");
    expect(relativeDays("2026-11-20", "2026-11-27")).toBe("7日前");
  });
  it("computes age", () => {
    expect(ageOf("1990-11-28", "2026-11-27")).toBe(35);
    expect(ageOf("1990-11-27", "2026-11-27")).toBe(36);
  });
});
