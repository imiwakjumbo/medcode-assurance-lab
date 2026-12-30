import Link from "next/link";
import { ReplayBadge, StateBadge, VerdictBadge } from "@/components/Badges";
import { Unavailable } from "@/components/Panels";
import { fetchRuns } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { safeLoad } from "@/lib/load";

export const dynamic = "force-dynamic";

export default async function RunsPage({ searchParams }: { searchParams: Promise<{ verdict?: string; replay?: string }> }) {
  const sp = await searchParams;
  const query = new URLSearchParams();
  if (sp.verdict) query.set("verdict", sp.verdict);
  if (sp.replay === "only") query.set("is_replay", "true");
  const result = await safeLoad(() => fetchRuns(query.toString() ? `&${query.toString()}` : ""));
  if (!result.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Evaluation Runs</h1>
        <Unavailable message={result.error} />
      </main>
    );
  }
  const runs = result.data.runs;
  return (
    <main>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Evaluation Runs</h1>
          <p className="muted text-sm">
            One canonical record per run, shared by CLI, API and this dashboard. State and verdict are separate fields.
          </p>
        </div>
        <form method="get" className="flex flex-wrap items-center gap-2 text-xs" aria-label="Filter runs">
          <label htmlFor="verdict" className="muted">
            Verdict
          </label>
          <select id="verdict" name="verdict" className="rounded border bg-slate-800 px-2 py-1 text-slate-100" defaultValue={sp.verdict ?? ""}>
            <option value="">All</option>
            <option value="PASS">PASS</option>
            <option value="FAIL">FAIL</option>
            <option value="CRITICAL_FAIL">CRITICAL_FAIL</option>
            <option value="INVALID_RUN">INVALID_RUN</option>
            <option value="NONE">No verdict</option>
          </select>
          <label htmlFor="replay" className="muted">
            Show
          </label>
          <select id="replay" name="replay" className="rounded border bg-slate-800 px-2 py-1 text-slate-100" defaultValue={sp.replay ?? ""}>
            <option value="">Live and replays</option>
            <option value="only">Replays only</option>
          </select>
          <button type="submit" className="rounded bg-teal-500 px-3 py-1 font-medium text-slate-900 hover:bg-teal-300">
            Apply
          </button>
        </form>
      </div>
      <div className="panel overflow-x-auto" data-testid="runs-table">
        <table className="grid">
          <thead>
            <tr>
              <th>Created</th>
              <th>Run</th>
              <th>Task</th>
              <th>Sample kind</th>
              <th>State</th>
              <th>Verdict</th>
              <th>Replay</th>
            </tr>
          </thead>
          <tbody>
            {runs.length === 0 && (
              <tr>
                <td colSpan={7} className="muted">
                  No runs match.
                </td>
              </tr>
            )}
            {runs.map((r) => (
              <tr key={r.run_id} data-testid="run-row">
                <td className="muted text-xs">{formatDateTime(r.created_at)}</td>
                <td>
                  <Link href={`/runs/${r.run_id}`} className="text-sky-300 underline decoration-dotted hover:text-sky-200">
                    <span className="mono">{r.run_id.slice(0, 18)}…</span>
                  </Link>
                </td>
                <td className="mono">{r.task_id}</td>
                <td className="text-xs">{r.sample_kind?.replaceAll("_", " ") ?? "—"}</td>
                <td>
                  <StateBadge state={r.state} />
                </td>
                <td>
                  <VerdictBadge verdict={r.verdict} />
                </td>
                <td>{r.is_replay ? <ReplayBadge /> : <span className="muted text-xs">live run</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </main>
  );
}
