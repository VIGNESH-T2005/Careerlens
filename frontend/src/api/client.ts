import type {
  DataSource,
  EvaluationResponse,
  HealthResponse,
  JobDetail,
  MetaResponse,
  SearchRequest,
  SearchResponse,
} from "./types.ts";

/** An error returned by (or while calling) the API. status 0 means the server could not be reached. */
export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function isAbortError(error: unknown): boolean {
  return typeof error === "object" && error !== null && (error as { name?: string }).name === "AbortError";
}

/** A readable message for any error thrown while calling the API. */
export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong. Please try again.";
}

/**
 * FastAPI reports errors as {"detail": "text"} (our own errors) or
 * {"detail": [{"loc": [...], "msg": "..."}]} (validation errors). Turn both into one sentence.
 */
export function extractErrorMessage(body: unknown, status: number): string {
  const detail = typeof body === "object" && body !== null ? (body as { detail?: unknown }).detail : undefined;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const parts = detail.slice(0, 3).map((item) => {
      const entry = item as { loc?: unknown; msg?: unknown };
      const where = Array.isArray(entry.loc) ? entry.loc.filter((p) => p !== "body").join(".") : "";
      const what = typeof entry.msg === "string" ? entry.msg : "invalid value";
      return where ? `${where}: ${what}` : what;
    });
    return `Please check your input. ${parts.join("; ")}`;
  }
  return `The request failed (HTTP ${status}).`;
}

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export function createApiClient(baseUrl: string, fetchFn: FetchLike = (input, init) => fetch(input, init)) {
  const root = `${baseUrl.replace(/\/+$/, "")}/api`;

  async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (init.body !== undefined) headers["Content-Type"] = "application/json";

    let response: Response;
    try {
      response = await fetchFn(`${root}${path}`, { ...init, headers });
    } catch (error) {
      if (isAbortError(error)) throw error; // the caller cancelled on purpose
      throw new ApiError("Cannot reach the CareerLens API. Is the backend running?", 0);
    }

    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null; // an empty or non-JSON body
    }
    if (!response.ok) throw new ApiError(extractErrorMessage(body, response.status), response.status);
    return body as T;
  }

  return {
    health: (signal?: AbortSignal) => request<HealthResponse>("/health", { signal }),

    meta: (dataSource: DataSource = "auto", signal?: AbortSignal) =>
      request<MetaResponse>(`/meta?${new URLSearchParams({ data_source: dataSource })}`, { signal }),

    search: (body: SearchRequest, signal?: AbortSignal) =>
      request<SearchResponse>("/search", { method: "POST", body: JSON.stringify(body), signal }),

    jobDetail: (jobId: string, dataSource: DataSource = "auto", signal?: AbortSignal) =>
      request<JobDetail>(`/jobs/${encodeURIComponent(jobId)}?${new URLSearchParams({ data_source: dataSource })}`, {
        signal,
      }),

    evaluation: (signal?: AbortSignal) => request<EvaluationResponse>("/evaluation", { signal }),
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;
