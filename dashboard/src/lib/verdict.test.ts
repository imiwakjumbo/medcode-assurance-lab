import { REPLAY_LABEL, TONE_CLASSES, VERDICT_ORDER, presentState, presentVerdict, verdictCounts } from "./verdict";
import { formatDateTime, formatDuration, formatRatio, plural, shortDigest, titleCase } from "./format";
import type { Verdict } from "./types";

describe("verdict presentation mirrors the authoritative policy", () => {
  const expected: Record<Verdict, { tone: string; exit: number }> = {
    PASS: { tone: "pass", exit: 0 },
    FAIL: { tone: "fail", exit: 4 },
    CRITICAL_FAIL: { tone: "critical", exit: 5 },
    INVALID_RUN: { tone: "invalid", exit: 6 },
  };
  it.each(VERDICT_ORDER as Verdict[])("%s has a stable label, tone and CLI exit code", (v) => {
    const p = presentVerdict(v);
    expect(p.label).toBe(v);
    expect(p.tone).toBe(expected[v].tone);
    expect(p.exitCode).toBe(expected[v].exit);
    expect(p.summary.length).toBeGreaterThan(10);
    expect(TONE_CLASSES[p.tone]).toContain("border");
  });

  it("a missing verdict is presented as NO VERDICT, never as PASS", () => {
    expect(presentVerdict(null).label).toBe("NO VERDICT");
    expect(presentVerdict(undefined).label).toBe("NO VERDICT");
    expect(presentVerdict("PASS").label).not.toBe(presentVerdict(null).label);
  });

  it("keeps execution state visually distinct from the verdict", () => {
    expect(presentState("COMPLETED").tone).toBe("pass");
    expect(presentState("TERMINATED").tone).toBe("invalid");
    expect(presentState("CANCELLED").tone).toBe("neutral");
    expect(presentState("RUNNING").tone).toBe("replay");
    expect(presentState("WEIRD").label).toBe("WEIRD");
  });

  it("always reports all four verdict keys even when the API returns a partial map", () => {
    expect(verdictCounts({ PASS: 3 })).toEqual({ PASS: 3, FAIL: 0, CRITICAL_FAIL: 0, INVALID_RUN: 0 });
    expect(verdictCounts(undefined)).toEqual({ PASS: 0, FAIL: 0, CRITICAL_FAIL: 0, INVALID_RUN: 0 });
  });

  it("labels replays unambiguously", () => {
    expect(REPLAY_LABEL).toBe("RECORDED REPLAY");
  });
});

describe("formatting helpers", () => {
  it("formats ISO timestamps deterministically", () => {
    expect(formatDateTime("2026-12-30T10:11:12+02:00")).toBe("2026-12-30 08:11:12 UTC");
    expect(formatDateTime(null)).toBe("—");
    expect(formatDateTime("garbage")).toBe("garbage");
  });
  it("shortens digests with the sha256 prefix stripped", () => {
    expect(shortDigest("sha256:" + "a".repeat(64), 8)).toBe("aaaaaaaa…");
    expect(shortDigest("b".repeat(64), 4)).toBe("bbbb…");
    expect(shortDigest(null)).toBe("—");
  });
  it("formats durations and ratios", () => {
    expect(formatDuration(250)).toBe("250 ms");
    expect(formatDuration(1500)).toBe("1.50 s");
    expect(formatDuration(null)).toBe("—");
    expect(formatRatio(0.625)).toBe("62.5%");
    expect(formatRatio(null)).toBe("—");
  });
  it("title-cases slugs and pluralises", () => {
    expect(titleCase("CLINICAL_DATA_INTEGRITY")).toBe("Clinical Data Integrity");
    expect(titleCase("FHIR_R4_INTEROPERABILITY")).toBe("FHIR R4 Interoperability");
    expect(titleCase("LABORATORY_ETL")).toBe("Laboratory ETL");
    expect(titleCase("HEALTHCARE_API_SECURITY")).toBe("Healthcare API Security");
    expect(plural(1, "run")).toBe("1 run");
    expect(plural(2, "run")).toBe("2 runs");
  });
});
