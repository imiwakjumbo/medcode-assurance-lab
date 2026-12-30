import { Panel, Unavailable } from "@/components/Panels";
import { fetchResearch } from "@/lib/api";
import { safeLoad } from "@/lib/load";

export const dynamic = "force-dynamic";

export default async function ResearchPage() {
  const result = await safeLoad(fetchResearch);
  if (!result.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Research Analysis</h1>
        <Unavailable message={result.error} />
      </main>
    );
  }
  const data = result.data;
  return (
    <main>
      <h1 className="text-2xl font-semibold">Research Analysis</h1>
      <p className="muted mb-4 text-sm">Track C (AI coding-agent comparisons). Nothing is shown until a frozen, authorised study has actually run.</p>
      <Panel testId="research-status">
        <p className="font-mono text-sm text-amber-200" data-testid="research-status-code">
          {data.status}
        </p>
        <p className="mt-2 text-sm">{data.notice}</p>
        <dl className="mt-3 grid grid-cols-2 gap-3 text-sm">
          <div>
            <dt className="muted text-xs">Experiments recorded</dt>
            <dd className="text-2xl font-semibold tabular-nums">{data.counts.experiments}</dd>
          </div>
          <div>
            <dt className="muted text-xs">Trials recorded</dt>
            <dd className="text-2xl font-semibold tabular-nums">{data.counts.trials}</dd>
          </div>
        </dl>
      </Panel>
      <p className="muted mt-4 max-w-3xl text-xs">
        Research integrity: protocols, tasks, oracles, policies and exclusions are frozen before any experiment; findings on public tasks are never
        described as held-out results; twelve tasks are insufficient for broad claims across healthcare software; no hypotheses are claimed proven.
      </p>
    </main>
  );
}
