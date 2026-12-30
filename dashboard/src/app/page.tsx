import Link from "next/link";
import { Panel, RiskNotice, StatCard, Unavailable } from "@/components/Panels";
import { StateBadge, VerdictBadge } from "@/components/Badges";
import { fetchOverview } from "@/lib/api";
import { formatDateTime, titleCase } from "@/lib/format";
import { safeLoad } from "@/lib/load";
import { VERDICT_ORDER, verdictCounts } from "@/lib/verdict";

export const dynamic = "force-dynamic";

export default async function OverviewPage() {
  const result = await safeLoad(fetchOverview);
  if (!result.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Overview</h1>
        <Unavailable message={result.error} />
      </main>
    );
  }
  const data = result.data;
  const counts = verdictCounts(data.verdict_counts);
  const liveTotal = Object.values(data.live_runs).reduce((a, b) => a + b, 0);
  return (
    <main>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Overview</h1>
          <p className="muted text-sm">Actual data from the canonical evaluation records. Nothing on this page is simulated.</p>
        </div>
        <div className="muted text-xs">Last live run: {formatDateTime(data.last_live_run_at)}</div>
      </div>

      <div className="mb-4">
        <RiskNotice notice={data.capabilities.residual_risk_notice} />
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatCard label="Live runs" value={liveTotal} hint="Excludes recorded replays" />
        <StatCard label="Recorded replays" value={data.replay_count} hint="Labelled RECORDED REPLAY" />
        <StatCard label="Validated tasks" value={`${data.tasks.accepted} / ${data.tasks.total}`} hint="Accepted / registered" />
        <StatCard label="Research trials" value={data.research_trials} hint="None until a study is authorised" />
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="verdict-counts">
        {VERDICT_ORDER.map((v) => (
          <StatCard key={v} label={v} value={counts[v]} tone={v === "PASS" ? "pass" : v === "FAIL" ? "fail" : v === "CRITICAL_FAIL" ? "critical" : "invalid"} />
        ))}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Tasks by category" testId="tasks-by-category">
          <table className="grid">
            <thead>
              <tr>
                <th>Category</th>
                <th>Tasks</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(data.tasks.by_category).map(([cat, n]) => (
                <tr key={cat}>
                  <td>{titleCase(cat)}</td>
                  <td className="tabular-nums">{n}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <Panel title="Trusted samples by kind" testId="samples-by-kind">
          <table className="grid">
            <thead>
              <tr>
                <th>Kind</th>
                <th>Approved samples</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(data.trusted_samples_by_kind).map(([kind, n]) => (
                <tr key={kind}>
                  <td>{titleCase(kind)}</td>
                  <td className="tabular-nums">{n}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted mt-2 text-xs">
            Only these hash-pinned, project-supplied samples may execute. Users cannot substitute them.
          </p>
        </Panel>
      </div>

      <Panel title="Recent live runs" testId="recent-runs" className="mt-4">
        <div className="overflow-x-auto">
        <table className="grid">
          <thead>
            <tr>
              <th>Run</th>
              <th>Task</th>
              <th>Sample</th>
              <th>State</th>
              <th>Verdict</th>
            </tr>
          </thead>
          <tbody>
            {data.recent_runs.length === 0 && (
              <tr>
                <td colSpan={5} className="muted">
                  No live runs yet.
                </td>
              </tr>
            )}
            {data.recent_runs.map((r) => (
              <tr key={r.run_id}>
                <td>
                  <Link href={`/runs/${r.run_id}`} className="text-sky-300 underline decoration-dotted hover:text-sky-200">
                    <span className="mono">{r.run_id.slice(0, 18)}…</span>
                  </Link>
                </td>
                <td className="mono">{r.task_id}</td>
                <td className="text-xs">{r.sample_kind?.replaceAll("_", " ")}</td>
                <td>
                  <StateBadge state={r.state} />
                </td>
                <td>
                  <VerdictBadge verdict={r.verdict} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </Panel>
    </main>
  );
}
