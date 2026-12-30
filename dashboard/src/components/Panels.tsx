export function RiskNotice({ notice, compact = false }: { notice: string; compact?: boolean }) {
  return (
    <aside
      role="note"
      aria-label="Residual risk notice"
      className={`rounded-md border border-amber-400/50 bg-amber-500/10 text-amber-100 ${compact ? "px-3 py-2 text-xs" : "px-4 py-3 text-sm"}`}
      data-testid="risk-notice"
    >
      <strong className="font-semibold">Residual risk notice. </strong>
      <span className="text-amber-100/90">{notice.replace(/^RESIDUAL RISK NOTICE: /, "")}</span>
    </aside>
  );
}

export function Panel({ title, children, actions, testId, className = "" }: { title?: string; children: React.ReactNode; actions?: React.ReactNode; testId?: string; className?: string }) {
  return (
    <section className={`panel p-4 ${className}`} data-testid={testId}>
      {(title || actions) && (
        <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-base font-semibold">{title}</h2>}
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}

export function StatCard({ label, value, hint, tone = "neutral" }: { label: string; value: string | number; hint?: string; tone?: string }) {
  const tones: Record<string, string> = {
    pass: "text-emerald-300",
    fail: "text-amber-300",
    critical: "text-rose-300",
    invalid: "text-slate-300",
    neutral: "text-white",
  };
  return (
    <div className="panel p-4" data-testid={`stat-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`}>
      <div className="muted text-xs font-medium uppercase tracking-wide">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${tones[tone] ?? tones.neutral}`}>{value}</div>
      {hint && <div className="muted mt-1 text-xs">{hint}</div>}
    </div>
  );
}

export function Unavailable({ message }: { message: string }) {
  return (
    <div className="panel border-rose-400/40 p-4 text-sm text-rose-100" role="alert" data-testid="api-unavailable">
      <strong>Canonical API unavailable.</strong> The dashboard shows only data read from the REST API; it never fabricates or caches
      verdicts. <span className="muted">{message}</span>
    </div>
  );
}
