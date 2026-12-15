import { describe, expect, it } from "vitest";
import { fmtMs, fmtPct, fmtUsd, humanize, initials, plural, timeAgo } from "./format";

describe("formatters", () => {
  it("formats currency with precision that scales with magnitude", () => {
    expect(fmtUsd(0)).toBe("$0.00");
    expect(fmtUsd(0.00042)).toBe("$0.0004");
    expect(fmtUsd(12.345)).toBe("$12.35");
    expect(fmtUsd(1520)).toBe("$1,520");
  });
  it("formats durations", () => {
    expect(fmtMs(340)).toBe("340 ms");
    expect(fmtMs(2450)).toBe("2.5 s");
    expect(fmtMs(125000)).toBe("2m 5s");
  });
  it("formats percentages and missing values", () => {
    expect(fmtPct(null)).toBe("n/a");
    expect(fmtPct(92.345)).toBe("92.3%");
    expect(fmtPct(100)).toBe("100%");
  });
  it("produces relative times", () => {
    expect(timeAgo(null)).toBe("never");
    expect(timeAgo(new Date(Date.now() - 5 * 60_000).toISOString())).toBe("5m ago");
    expect(timeAgo(new Date(Date.now() - 3 * 86_400_000).toISOString())).toBe("3d ago");
  });
  it("derives initials and human labels", () => {
    expect(initials("Avery Chen")).toBe("AC");
    expect(humanize("waiting_approval")).toBe("Waiting approval");
  });
});

describe("plural", () => {
  it("uses the singular only for exactly one", () => {
    expect(plural(1, "chunk")).toBe("1 chunk");
    expect(plural(0, "chunk")).toBe("0 chunks");
    expect(plural(1200, "person", "people")).toBe("1,200 people");
  });
});
