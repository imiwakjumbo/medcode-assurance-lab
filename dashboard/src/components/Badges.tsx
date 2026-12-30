import type { RunState, Verdict } from "@/lib/types";
import { REPLAY_LABEL, TONE_CLASSES, presentState, presentVerdict } from "@/lib/verdict";

export function VerdictBadge({ verdict, className = "" }: { verdict: Verdict | string | null | undefined; className?: string }) {
  const p = presentVerdict(verdict as Verdict);
  return (
    <span
      data-testid={`verdict-badge-${p.label}`}
      className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-xs font-semibold tracking-wide ${TONE_CLASSES[p.tone]} ${className}`}
    >
      {p.label}
    </span>
  );
}

export function StateBadge({ state }: { state: RunState | string }) {
  const p = presentState(state);
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-xs ${TONE_CLASSES[p.tone]}`} data-testid="state-badge">
      {p.label}
    </span>
  );
}

export function ReplayBadge({ classification = "PUBLIC", className = "" }: { classification?: string; className?: string }) {
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-md border px-2 py-0.5 text-xs font-semibold ${TONE_CLASSES.replay} ${className}`}
      data-testid="replay-badge"
    >
      <span aria-hidden="true">●</span>
      {REPLAY_LABEL} · {classification}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  const cls =
    severity === "CRITICAL"
      ? "text-rose-200"
      : severity === "MAJOR"
        ? "text-amber-200"
        : "text-slate-300";
  return <span className={`font-mono text-xs font-semibold ${cls}`}>{severity}</span>;
}

export function OutcomeBadge({ outcome }: { outcome: string }) {
  const cls =
    outcome === "PASSED"
      ? "text-emerald-200"
      : outcome === "FAILED"
        ? "text-rose-200"
        : "text-slate-300";
  return <span className={`font-mono text-xs font-semibold ${cls}`}>{outcome}</span>;
}
