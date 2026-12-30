import "server-only";
import type { Capabilities, DemoSummary, Overview, RunView, TaskSummary } from "./types";

/**
 * Server-side API client. The dashboard never talks to the database directly and never
 * adjudicates: every number and verdict shown comes from the canonical REST API record.
 * The service token stays on the server (never shipped to the browser bundle).
 */

export class ApiUnavailableError extends Error {
  constructor(message: string, public readonly status?: number) {
    super(message);
    this.name = "ApiUnavailableError";
  }
}

export function apiConfig(): { baseUrl: string; token: string | null; configured: boolean } {
  const baseUrl = (process.env.MEDCODE_API_URL || "http://127.0.0.1:8080").replace(/\/$/, "");
  const token = process.env.MEDCODE_API_TOKEN || null;
  return { baseUrl, token, configured: Boolean(token) };
}

export async function apiGet<T>(path: string, revalidateSeconds = 0): Promise<T> {
  const { baseUrl, token, configured } = apiConfig();
  if (!configured) {
    throw new ApiUnavailableError("Dashboard service token is not configured (MEDCODE_API_TOKEN).");
  }
  const res = await fetch(`${baseUrl}/api/v1${path}`, {
    headers: { Accept: "application/json", Authorization: `Bearer ${token}` },
    cache: revalidateSeconds > 0 ? "default" : "no-store",
    next: revalidateSeconds > 0 ? { revalidate: revalidateSeconds } : undefined,
  });
  if (!res.ok) {
    let detail = "";
    try {
      const body = await res.json();
      detail = body?.detail || body?.title || "";
    } catch {
      /* non-JSON error body */
    }
    throw new ApiUnavailableError(`API ${res.status} for ${path}${detail ? `: ${detail}` : ""}`, res.status);
  }
  return (await res.json()) as T;
}

export const fetchOverview = () => apiGet<Overview>("/overview");
export const fetchCapabilities = () => apiGet<Capabilities>("/system/capabilities");
export const fetchTasks = () => apiGet<{ tasks: TaskSummary[]; count: number }>("/tasks");
export const fetchTask = (taskId: string, version?: string) =>
  apiGet<{ manifest: Record<string, unknown>; summary: TaskSummary; issue_statement: string; trusted_samples: { sample_id: string; kind: string; artifact_sha256: string }[] }>(
    `/tasks/${encodeURIComponent(taskId)}/revisions/${encodeURIComponent(version || "latest")}`,
  );
export const fetchRuns = (query = "") => apiGet<{ runs: import("./types").Run[]; count: number }>(`/runs?limit=100${query}`);
export const fetchRun = (runId: string) => apiGet<RunView>(`/runs/${encodeURIComponent(runId)}`);
export const fetchDemos = () => apiGet<{ demonstrations: DemoSummary[]; count: number; label: string; notice: string }>("/demonstrations");
export const fetchDemo = (demoId: string) => apiGet<Record<string, unknown>>(`/demonstrations/${encodeURIComponent(demoId)}`);
export const fetchResearch = () => apiGet<{ status: string; notice: string; experiments: unknown[]; trials: unknown[]; counts: { experiments: number; trials: number } }>("/research");
