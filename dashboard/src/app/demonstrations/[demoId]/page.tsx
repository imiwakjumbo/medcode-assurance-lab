import Link from "next/link";
import { notFound } from "next/navigation";
import { ReplayBadge, VerdictBadge } from "@/components/Badges";
import { Panel, Unavailable } from "@/components/Panels";
import { fetchDemo } from "@/lib/api";
import { formatDateTime, shortDigest } from "@/lib/format";
import { safeLoad } from "@/lib/load";

export const dynamic = "force-dynamic";

interface DemoDoc {
  demo_id: string;
  label: string;
  classification: string;
  recorded_at: string;
  source_run_id: string | null;
  sanitized: boolean;
  sanitization: Record<string, boolean>;
  notes: string;
  task: { task_id: string; task_version: string; category: string; title: string };
  sample: { sample_id: string; kind: string; intended_outcome: string; description: string };
  bundle: {
    run: { run_id: string; state: string; error_code: string | null; created_at: string; duration_ms: number | null; is_replay: boolean };
    observations: { oracle_id: string; family: string; severity: string; outcome: string; description: string }[];
    verdict: { verdict: string; reason_code: string; policy_version: string; evidence_manifest_digest: string | null; failed_critical_oracles: string[]; failed_mandatory_oracles: string[] } | null;
    evidence_manifest: { artifacts: { kind: string; digest: string; size: number }[] };
  };
}

export default async function DemoDetailPage({ params }: { params: Promise<{ demoId: string }> }) {
  const { demoId } = await params;
  const result = await safeLoad(() => fetchDemo(demoId));
  if (!result.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Demonstration {demoId}</h1>
        <Unavailable message={result.error} />
      </main>
    );
  }
  const demo = result.data as unknown as DemoDoc;
  if (!demo.bundle?.run) notFound();
  const { bundle } = demo;
  return (
    <main>
      <p className="muted text-xs">
        <Link href="/demonstrations" className="text-sky-300 hover:text-sky-200">
          ← Evidence Explorer
        </Link>
      </p>
      <div className="mt-1 flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">{demo.task.title}</h1>
        <ReplayBadge classification={demo.classification} />
        <VerdictBadge verdict={bundle.verdict?.verdict} />
      </div>
      <p className="muted text-sm">
        <span className="mono">{demo.task.task_id}</span>@{demo.task.task_version} · sample {demo.sample.kind.replaceAll("_", " ")} (
        <span className="mono">{demo.sample.sample_id}</span>) · recorded {formatDateTime(demo.recorded_at)} · source run{" "}
        <span className="mono">{demo.source_run_id}</span>
      </p>
      <div className="mt-3">
        <Panel testId="replay-explanation">
          <p className="text-xs text-sky-100">
            <strong>This is a recorded replay, not a new run.</strong> It reproduces a real evaluation executed by the validation pipeline.
            Sanitized: oracle source, reference-solution and patch text, artifact content and held-out material are never included
            {demo.sanitized ? "(verified by the sanitization flags on this record)." : "(sanitization flag missing on this record)."}
          </p>
          {demo.notes && <p className="muted mt-1 text-xs">{demo.notes}</p>}
        </Panel>
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Panel title="Verdict (as recorded)" testId="replay-verdict">
          {bundle.verdict ? (
            <dl className="grid gap-y-1 text-xs">
              <dt className="muted">Reason code</dt>
              <dd className="mono">{bundle.verdict.reason_code}</dd>
              <dt className="muted">Policy</dt>
              <dd className="mono">v{bundle.verdict.policy_version}</dd>
              <dt className="muted">Failed critical</dt>
              <dd className="mono">{bundle.verdict.failed_critical_oracles.join(", ") || "none"}</dd>
              <dt className="muted">Failed mandatory</dt>
              <dd className="mono">{bundle.verdict.failed_mandatory_oracles.join(", ") || "none"}</dd>
              <dt className="muted">Evidence manifest</dt>
              <dd className="mono">{shortDigest(bundle.verdict.evidence_manifest_digest, 24)}</dd>
            </dl>
          ) : (
            <p className="muted text-sm">No verdict recorded.</p>
          )}
        </Panel>
        <Panel title="Oracle observations" className="lg:col-span-2" testId="replay-observations">
          <table className="grid">
            <thead>
              <tr>
                <th>Outcome</th>
                <th>Oracle</th>
                <th>Family</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {bundle.observations.map((o) => (
                <tr key={o.oracle_id}>
                  <td className={`mono text-xs font-semibold ${o.outcome === "PASSED" ? "text-emerald-200" : o.outcome === "FAILED" ? "text-rose-200" : "text-slate-300"}`}>
                    {o.outcome}
                  </td>
                  <td className="mono">{o.oracle_id}</td>
                  <td className="mono text-xs">{o.family}</td>
                  <td className="text-xs">{o.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
      <Panel title="Evidence artifacts (digests only; content withheld)" className="mt-4" testId="replay-artifacts">
        <ul className="grid gap-1 text-xs sm:grid-cols-2">
          {bundle.evidence_manifest.artifacts.map((a) => (
            <li key={a.digest} className="flex justify-between gap-2">
              <span className="mono">{a.kind}</span>
              <span className="mono muted">{shortDigest(a.digest, 14)}</span>
            </li>
          ))}
        </ul>
      </Panel>
    </main>
  );
}
