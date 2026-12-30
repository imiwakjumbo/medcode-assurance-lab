import Link from "next/link";
import { ReplayBadge, VerdictBadge } from "@/components/Badges";
import { Panel, Unavailable } from "@/components/Panels";
import { fetchDemos } from "@/lib/api";
import { formatDateTime, titleCase } from "@/lib/format";
import { safeLoad } from "@/lib/load";

export const dynamic = "force-dynamic";

export default async function DemonstrationsPage() {
  const result = await safeLoad(fetchDemos);
  if (!result.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Evidence Explorer</h1>
        <Unavailable message={result.error} />
      </main>
    );
  }
  const demos = result.data.demonstrations;
  const kinds = ["REFERENCE", "KNOWN_INVALID", "ALTERNATIVE_VALID", "BASELINE_PROBE", "PLATFORM_NEGATIVE_CONTROL"];
  const kindTitles: Record<string, string> = {
    REFERENCE: "Reference solution",
    KNOWN_INVALID: "Known-invalid patch (negative control)",
    ALTERNATIVE_VALID: "Alternative valid solution",
    BASELINE_PROBE: "Unrepaired baseline",
    PLATFORM_NEGATIVE_CONTROL: "Platform negative controls (INVALID_RUN)",
  };
  return (
    <main>
      <h1 className="text-2xl font-semibold">Evidence Explorer</h1>
      <p className="muted mb-4 max-w-3xl text-sm">
        Every item is a sanitized replay of a <strong>real prior run</strong> with its evidence manifest digests. Replays are never new runs,
        never count toward live statistics, and contain no oracle source, reference solution or held-out material.
      </p>
      <Panel className="mb-4" testId="demo-notice">
        <p className="text-sm text-sky-100">{result.data.notice}</p>
      </Panel>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" data-testid="demo-grid">
        {kinds.map((kind) => {
          const ofKind = demos.filter((d) => d.sample_kind === kind);
          return (
            <Panel key={kind} title={kindTitles[kind] ?? titleCase(kind)} testId={`demo-kind-${kind.toLowerCase()}`}>
              {ofKind.length === 0 && <p className="muted text-sm">No recorded replays of this kind yet.</p>}
              <ul className="space-y-3">
                {ofKind.map((d) => (
                  <li key={d.demo_id} className="rounded-md border border-slate-700/60 bg-slate-800/30 p-3" data-testid="demo-card">
                    <div className="flex flex-wrap items-center gap-2">
                      <VerdictBadge verdict={d.verdict} />
                      <ReplayBadge classification={d.classification} />
                    </div>
                    <div className="mt-2 text-sm">
                      <Link href={`/demonstrations/${d.demo_id}`} className="text-sky-300 underline decoration-dotted hover:text-sky-200">
                        {d.task_id} · {d.sample_id}
                      </Link>
                    </div>
                    <div className="muted text-xs">
                      Intended {d.intended_outcome} · recorded {formatDateTime(d.recorded_at)}
                      {d.reason_code ? ` · ${d.reason_code}` : ""}
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>
          );
        })}
      </div>
    </main>
  );
}
