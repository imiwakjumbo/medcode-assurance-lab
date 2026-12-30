import type { RunState, Verdict } from "./types";

export type Tone = "pass" | "fail" | "critical" | "invalid" | "neutral" | "replay";

export interface VerdictPresentation {
  label: string;
  tone: Tone;
  summary: string;
  /** Mirrors the CLI exit code for `medcode runs result`. */
  exitCode: number;
}

const PRESENTATIONS: Record<Verdict, VerdictPresentation> = {
  PASS: { label: "PASS", tone: "pass", exitCode: 0, summary: "Valid run; every mandatory applicable invariant passed." },
  FAIL: { label: "FAIL", tone: "fail", exitCode: 4, summary: "Valid run; a mandatory non-critical requirement failed." },
  CRITICAL_FAIL: { label: "CRITICAL_FAIL", tone: "critical", exitCode: 5, summary: "Valid run; a designated critical invariant was violated." },
  INVALID_RUN: { label: "INVALID_RUN", tone: "invalid", exitCode: 6, summary: "No authoritative evaluation possible (evidence, policy, environment or oracle error)." },
};

export const VERDICT_ORDER: Verdict[] = ["PASS", "FAIL", "CRITICAL_FAIL", "INVALID_RUN"];

export function presentVerdict(verdict: Verdict | null | undefined): VerdictPresentation {
  if (!verdict) return { label: "NO VERDICT", tone: "neutral", exitCode: 6, summary: "Cancelled or not yet adjudicated." };
  return PRESENTATIONS[verdict] ?? { label: verdict, tone: "neutral", exitCode: 1, summary: "" };
}

export const TONE_CLASSES: Record<Tone, string> = {
  pass: "bg-emerald-500/15 text-emerald-200 border-emerald-400/40",
  fail: "bg-amber-500/15 text-amber-200 border-amber-400/40",
  critical: "bg-rose-500/15 text-rose-200 border-rose-400/50",
  invalid: "bg-slate-400/15 text-slate-200 border-slate-400/40",
  neutral: "bg-slate-500/10 text-slate-300 border-slate-500/30",
  replay: "bg-sky-500/15 text-sky-200 border-sky-400/50",
};

export const REPLAY_LABEL = "RECORDED REPLAY";

export interface StatePresentation {
  label: string;
  tone: Tone;
}

export function presentState(state: RunState | string): StatePresentation {
  switch (state) {
    case "COMPLETED":
      return { label: state, tone: "pass" };
    case "TERMINATED":
      return { label: state, tone: "invalid" };
    case "CANCELLED":
      return { label: state, tone: "neutral" };
    case "RECEIVED":
    case "VALIDATING":
    case "QUEUED":
    case "PREPARING":
    case "RUNNING":
    case "COLLECTING":
    case "ADJUDICATING":
      return { label: state, tone: "replay" };
    default:
      return { label: String(state), tone: "neutral" };
  }
}

/** Counts for the four authoritative verdicts, always including all four keys (0 when absent). */
export function verdictCounts(counts: Record<string, number> | undefined | null): Record<Verdict, number> {
  const out = { PASS: 0, FAIL: 0, CRITICAL_FAIL: 0, INVALID_RUN: 0 } as Record<Verdict, number>;
  for (const v of VERDICT_ORDER) out[v] = counts?.[v] ?? 0;
  return out;
}
