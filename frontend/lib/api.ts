import { AnalysisJob, ArgumentAnalysis, ByokConfig } from "./types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
    this.name = "ApiError";
  }
}

export async function startAnalysis(
  argument: string,
  byok?: ByokConfig | null
): Promise<{ job_id: string; status?: string; cached?: boolean }> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const trimmedKey = byok?.apiKey?.trim();
  if (trimmedKey && byok) {
    headers["X-API-Key"] = trimmedKey;
    headers["X-Model-Provider"] = byok.provider;
    const trimmedModel = byok.modelName?.trim();
    if (trimmedModel) {
      headers["X-Model-Name"] = trimmedModel;
    }
  }

  const res = await fetch(`${BASE}/api/analyze`, {
    method: "POST",
    headers,
    body: JSON.stringify({ argument }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(data?.detail || "Failed to start analysis", res.status);
  }
  return res.json();
}

export async function getJobStatus(job_id: string): Promise<AnalysisJob> {
  const res = await fetch(`${BASE}/api/analyze/status/${job_id}`);
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(data?.detail || "Failed to fetch job status", res.status);
  }
  return res.json();
}

export async function getResult(job_id: string): Promise<ArgumentAnalysis> {
  const res = await fetch(`${BASE}/api/analyze/result/${job_id}`);
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(data?.detail || "Failed to fetch result", res.status);
  }
  return res.json();
}
