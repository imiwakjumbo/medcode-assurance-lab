import Link from "next/link";
import { notFound } from "next/navigation";
import { Panel, Unavailable } from "@/components/Panels";
import { fetchTask } from "@/lib/api";
import { safeLoad } from "@/lib/load";
import { shortDigest } from "@/lib/format";

export const dynamic = "force-dynamic";

export default async function TaskDetailPage({ params }: { params: Promise<{ taskId: string }> }) {
  const { taskId } = await params;
  const result = await safeLoad(() => fetchTask(taskId));
  if (!result.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Task {taskId}</h1>
        <Unavailable message={result.error} />
      </main>
    );
  }
  const { manifest, summary, issue_statement: issue, trusted_samples: samples } = result.data;
  if (!summary) notFound();
  const m = manifest as Record<string, unknown>;
  return (
    <main>
      <p className="muted text-xs">
        <Link href="/tasks" className="text-sky-300 hover:text-sky-200">
          ← Task Library
        </Link>
      </p>
      <h1 className="mt-1 text-2xl font-semibold">
        <span className="mono">{summary.task_id}</span> · {summary.title}
      </h1>
      <p className="muted text-sm">
        Version {summary.task_version} · {summary.category.replaceAll("_", " ")} · {summary.lifecycle_state} · {summary.visibility} · review:{" "}
        {summary.review_status.replaceAll("_", " ")}
      </p>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Panel title="Pinned revision" className="lg:col-span-1" testId="task-pins">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-xs">
            <dt className="muted">Manifest</dt>
            <dd className="mono">{shortDigest(summary.manifest_sha256, 20)}</dd>
            <dt className="muted">Baseline tree</dt>
            <dd className="mono">{shortDigest((m.baseline as { tree_digest?: string })?.tree_digest, 20)}</dd>
            <dt className="muted">Fixtures tree</dt>
            <dd className="mono">{shortDigest((m.fixtures as { tree_digest?: string })?.tree_digest, 20)}</dd>
            <dt className="muted">Oracle pack</dt>
            <dd className="mono">
              {summary.oracle_pack.pack_id}@{summary.oracle_pack.version}
              <br />
              {shortDigest(summary.oracle_pack.digest, 20)}
            </dd>
            <dt className="muted">Editable paths</dt>
            <dd className="mono">{summary.editable_paths.join(", ")}</dd>
            <dt className="muted">Execution policy</dt>
            <dd className="mono">{String(m.allowed_execution_policy)}</dd>
          </dl>
        </Panel>
        <Panel title="Approved trusted samples" className="lg:col-span-2" testId="task-samples">
          <table className="grid">
            <thead>
              <tr>
                <th>Sample</th>
                <th>Kind</th>
                <th>Artifact digest</th>
              </tr>
            </thead>
            <tbody>
              {samples.map((s) => (
                <tr key={s.sample_id}>
                  <td className="mono">{s.sample_id}</td>
                  <td className="text-xs">{s.kind.replaceAll("_", " ")}</td>
                  <td className="mono">{shortDigest(s.artifact_sha256, 20)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted mt-2 text-xs">
            Sample contents (including reference solutions) are held outside the repository and never shown here. Only digests are public.
          </p>
        </Panel>
      </div>
      <Panel title="Issue statement (public)" className="mt-4" testId="task-issue">
        <pre className="whitespace-pre-wrap text-sm">{issue}</pre>
      </Panel>
    </main>
  );
}
