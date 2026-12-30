import Link from "next/link";
import { OutcomeBadge, ReplayBadge, SeverityBadge, StateBadge, VerdictBadge } from "@/components/Badges";
import { Panel, RiskNotice, Unavailable } from "@/components/Panels";
import { fetchRun } from "@/lib/api";
import { formatDateTime, formatDuration, formatRatio, shortDigest } from "@/lib/format";
import { safeLoad } from "@/lib/load";
import { presentVerdict } from "@/lib/verdict";

export const dynamic = "force-dynamic";

export default async function RunDetailPage({ params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  const result = await safeLoad(() => fetchRun(runId));
  if (!result.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Run {runId}</h1>
        <Unavailable message={result.error} />
      </main>
    );
  }
  const { run, events, observations, verdict } = result.data;
  const presentation = presentVerdict(verdict?.verdict ?? null);
  return (
    <main>
      <p className="muted text-xs">
        <Link href="/runs" className="text-sky-300 hover:text-sky-200">
          ← Evaluation Runs
        </Link>
      </p>
      <div className="mt-1 flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">
          Run <span className="mono text-lg">{run.run_id}</span>
        </h1>
        <StateBadge state={run.state} />
        {run.is_replay && <ReplayBadge />}
      </div>
      <p className="muted text-sm">
        Task <span className="mono">{run.task_id}</span>@{run.task_version} · sample {run.sample_kind?.replaceAll("_", " ") ?? "—"} (
        <span className="mono">{run.sample_id ?? "—"}</span>) · created {formatDateTime(run.created_at)} · duration{" "}
        {formatDuration(run.duration_ms)}
      </p>

      <div className="mt-4" data-testid="verdict-summary">
        <Panel>
          <div className="flex flex-wrap items-center gap-3">
            <VerdictBadge verdict={verdict?.verdict} className="text-sm" />
            <span className="text-sm">{presentation.summary}</span>
          </div>
          {verdict ? (
            <dl className="mt-3 grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
              <div>
                <dt className="muted">Reason code</dt>
                <dd className="mono">{verdict.reason_code}</dd>
              </div>
              <div>
                <dt className="muted">Policy</dt>
                <dd className="mono">
                  v{verdict.policy_version} · {shortDigest(verdict.policy_digest, 16)}
                </dd>
              </div>
              <div>
                <dt className="muted">Failed critical oracles</dt>
                <dd className="mono">{verdict.failed_critical_oracles.join(", ") || "none"}</dd>
              </div>
              <div>
                <dt className="muted">Failed mandatory oracles</dt>
                <dd className="mono">{verdict.failed_mandatory_oracles.join(", ") || "none"}</dd>
              </div>
              <div>
                <dt className="muted">Evidence manifest</dt>
                <dd className="mono">{shortDigest(verdict.evidence_manifest_digest, 24)}</dd>
              </div>
              <div>
                <dt className="muted">Oracle pack</dt>
                <dd className="mono">
                  {run.oracle_pack_id}@{run.oracle_pack_version} · signature {run.signature_status || "—"}
                </dd>
              </div>
            </dl>
          ) : (
            <p className="muted mt-2 text-sm">
              {run.state === "CANCELLED" ? "Operator cancellation carries no coding verdict." : "No verdict has been recorded."}
            </p>
          )}
          {run.error_code && (
            <p className="mt-2 text-xs text-rose-200">
              Error code <span className="mono">{run.error_code}</span>
              {run.error_detail ? ` — ${run.error_detail}` : ""}
            </p>
          )}
        </Panel>
      </div>

      <div className="mt-4">
        <RiskNotice notice="RESIDUAL RISK NOTICE: Docker packaging does not prove containment of hostile code. This run executed only a project-supplied, hash-verified trusted sample. A single-machine deployment cannot guarantee protection against host, kernel, runtime, daemon or administrator compromise." compact />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Panel title="Oracle observations" className="lg:col-span-2" testId="observations">
          <table className="grid">
            <thead>
              <tr>
                <th>Outcome</th>
                <th>Oracle</th>
                <th>Family</th>
                <th>Severity</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {observations.map((o) => (
                <tr key={o.oracle_id} data-testid={`observation-${o.outcome.toLowerCase()}`}>
                  <td>
                    <OutcomeBadge outcome={o.outcome} />
                  </td>
                  <td className="mono">{o.oracle_id}</td>
                  <td className="mono text-xs">{o.family}</td>
                  <td>
                    <SeverityBadge severity={o.severity} />
                  </td>
                  <td className="text-xs">{o.description || o.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <div className="flex flex-col gap-4">
          <Panel title="Diagnostic scores (not authoritative)" testId="diagnostic-scores">
            {verdict ? (
              <>
                <div className="text-sm">
                  Overall:{" "}
                  <span className="mono">
                    {verdict.diagnostic_scores.overall.passed}/{verdict.diagnostic_scores.overall.total} ({formatRatio(verdict.diagnostic_scores.overall.ratio)})
                  </span>
                </div>
                <table className="grid mt-2">
                  <tbody>
                    {Object.entries(verdict.diagnostic_scores.families).map(([fam, v]) => (
                      <tr key={fam}>
                        <td className="mono">{fam}</td>
                        <td className="mono">{formatRatio(v.ratio)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="muted mt-2 text-xs">These ratios never change the verdict.</p>
              </>
            ) : (
              <p className="muted text-sm">—</p>
            )}
          </Panel>
          <Panel title="Lifecycle events" testId="events">
            <ol className="space-y-1 text-xs">
              {events.map((e) => (
                <li key={e.seq} className="flex justify-between gap-2">
                  <span className="mono">{e.to_state}</span>
                  <span className="muted">{formatDateTime(e.at)}</span>
                </li>
              ))}
            </ol>
          </Panel>
          <Panel title="Evidence artifacts (digests only)" testId="artifacts">
            <ul className="space-y-1 text-xs">
              {result.data.artifacts.map((a) => (
                <li key={a.sha256} className="flex justify-between gap-2">
                  <span className="mono">{a.kind}</span>
                  <span className="mono muted">{shortDigest(a.digest, 12)}</span>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </main>
  );
}
