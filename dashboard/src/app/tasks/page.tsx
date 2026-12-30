import Link from "next/link";
import { Unavailable } from "@/components/Panels";
import { fetchTasks } from "@/lib/api";
import { titleCase } from "@/lib/format";
import { safeLoad } from "@/lib/load";
import { shortDigest } from "@/lib/format";

export const dynamic = "force-dynamic";

export default async function TasksPage() {
  const result = await safeLoad(fetchTasks);
  if (!result.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Task Library</h1>
        <Unavailable message={result.error} />
      </main>
    );
  }
  const { tasks } = result.data;
  return (
    <main>
      <h1 className="text-2xl font-semibold">Task Library</h1>
      <p className="muted mb-4 text-sm">
        Public task revisions from the verified public pack. Each task is pinned (baseline digest, fixture digest, oracle pack digest) and
        immutable; a change publishes a new version.
      </p>
      <div className="panel overflow-x-auto" data-testid="task-table">
        <table className="grid">
          <thead>
            <tr>
              <th>Task</th>
              <th>Category</th>
              <th>Title</th>
              <th>Lifecycle</th>
              <th>Review</th>
              <th>Rights</th>
              <th>Manifest</th>
            </tr>
          </thead>
          <tbody>
            {tasks.map((t) => (
              <tr key={`${t.task_id}@${t.task_version}`}>
                <td>
                  <Link href={`/tasks/${t.task_id}`} className="text-sky-300 underline decoration-dotted hover:text-sky-200">
                    <span className="mono">{t.task_id}</span>
                  </Link>
                  <span className="muted ml-1 text-xs">v{t.task_version}</span>
                </td>
                <td className="text-xs">{titleCase(t.category)}</td>
                <td className="max-w-md">{t.title}</td>
                <td className="mono text-xs">{t.lifecycle_state}</td>
                <td className="mono text-xs">{t.review_status.replaceAll("_", " ")}</td>
                <td className="mono text-xs">{t.rights_status}</td>
                <td className="mono text-xs">{shortDigest(t.manifest_sha256, 12)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </main>
  );
}
