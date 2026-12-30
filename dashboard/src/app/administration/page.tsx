import { Panel, RiskNotice, Unavailable } from "@/components/Panels";
import { fetchCapabilities, fetchRuns } from "@/lib/api";
import { formatDateTime, shortDigest, titleCase } from "@/lib/format";
import { safeLoad } from "@/lib/load";

export const dynamic = "force-dynamic";

export default async function AdministrationPage() {
  const caps = await safeLoad(fetchCapabilities);
  if (!caps.ok) {
    return (
      <main>
        <h1 className="mb-4 text-2xl font-semibold">Administration / Policy</h1>
        <Unavailable message={caps.error} />
      </main>
    );
  }
  const c = caps.data;
  const replays = await safeLoad(() => fetchRuns("&is_replay=true&limit=1"));
  return (
    <main>
      <h1 className="text-2xl font-semibold">Administration / Policy</h1>
      <p className="muted mb-4 text-sm">What this instance is allowed to do. Derived from configuration and policy documents; nothing here is editable from the UI.</p>
      <div className="mb-4">
        <RiskNotice notice={c.residual_risk_notice} />
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Panel title="Execution capabilities" testId="capabilities">
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 text-sm">
            <dt className="muted">Execution policy mode</dt>
            <dd className="mono" data-testid="policy-mode">
              {c.execution_policy_mode}
            </dd>
            <dt className="muted">General user-patch execution</dt>
            <dd className="mono font-semibold text-rose-200" data-testid="general-patch-execution">
              {c.general_patch_execution ? "ENABLED" : "DISABLED"}
            </dd>
            <dt className="muted">Trusted-sample execution</dt>
            <dd className="mono">{c.trusted_sample_execution ? "AVAILABLE" : "UNAVAILABLE"}</dd>
            <dt className="muted">Release verification mode</dt>
            <dd className="mono">{c.release_verification_mode}</dd>
            <dt className="muted">Approved signing mechanism</dt>
            <dd className="mono" data-testid="signing-approved">
              {c.signing_mechanism_approved ? "YES" : "NONE"}
            </dd>
            <dt className="muted">External security review</dt>
            <dd className="mono">{c.external_security_review}</dd>
            <dt className="muted">Environment</dt>
            <dd className="mono">{c.environment}</dd>
            <dt className="muted">Oracle repeats per run</dt>
            <dd className="mono">{c.oracle_repeats}</dd>
            <dt className="muted">Residual-risk acknowledgement</dt>
            <dd className="mono">{c.requires_risk_acknowledgement ? "REQUIRED" : "pre-acknowledged via env"}</dd>
            <dt className="muted">Database</dt>
            <dd className="mono">{c.database_ready ? "READY" : "UNAVAILABLE"}</dd>
          </dl>
        </Panel>
        <Panel title="Supported host profile" testId="host-profile">
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 text-sm">
            {Object.entries(c.supported_host_profile).map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="muted">{titleCase(k)}</dt>
                <dd className="mono">{String(v)}</dd>
              </div>
            ))}
          </dl>
          <p className="muted mt-3 text-xs">
            Hosts outside this profile fail closed ({c.execution_policy_mode}). No macOS or Windows support is claimed.
          </p>
        </Panel>
      </div>
      <Panel title="Recorded replays in the store" className="mt-4" testId="admin-replays">
        {replays.ok ? (
          <p className="text-sm">
            Imported replays: <span className="mono">{replays.data.count}</span> (showing first page). Replays are labelled RECORDED REPLAY and are excluded
            from live run statistics. Last replay: {replays.data.runs[0] ? formatDateTime(replays.data.runs[0].created_at) : "—"}
            {replays.data.runs[0] ? ` · digest ${shortDigest(replays.data.runs[0].policy_digest, 12)}` : ""}
          </p>
        ) : (
          <p className="muted text-sm">{replays.error}</p>
        )}
      </Panel>
    </main>
  );
}
