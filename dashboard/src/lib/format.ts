/** Formatting helpers shared by all dashboard pages. */

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}

export function shortDigest(digest: string | null | undefined, length = 16): string {
  if (!digest) return "—";
  const hex = digest.startsWith("sha256:") ? digest.slice(7) : digest;
  return `${hex.slice(0, length)}…`;
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatRatio(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined) return "—";
  return `${(ratio * 100).toFixed(1)}%`;
}

const ACRONYMS: Record<string, string> = { fhir: "FHIR", api: "API", etl: "ETL", r4: "R4", id: "ID", utc: "UTC", sql: "SQL" };

export function titleCase(slug: string): string {
  return slug
    .toLowerCase()
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((w) => ACRONYMS[w] ?? w[0].toUpperCase() + w.slice(1))
    .join(" ");
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}
