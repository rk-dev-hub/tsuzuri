import { describe, expect, it } from "vitest";
import { snap, toMinutes, toX, visibleRange } from "./timeline";

describe("timeline", () => {
  it("snaps to 15 minutes", () => {
    expect(snap(607)).toBe(600);
    expect(snap(608)).toBe(615);
  });
  it("converts both ways", () => {
    expect(toX(600, 540, 2)).toBe(120);
    expect(toMinutes(120, 540, 2)).toBe(600);
    expect(toMinutes(131, 540, 2)).toBe(600);
  });
  it("covers all windows by the hour", () => {
    expect(visibleRange([[570, 1080], [600, 1270]])).toEqual([540, 1320]);
    expect(visibleRange([])).toEqual([540, 1260]);
  });
});
