import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError, createApiClient, errorMessage, extractErrorMessage, isAbortError } from "../src/api/client.ts";
import type { FetchLike } from "../src/api/client.ts";
import type { SearchRequest } from "../src/api/types.ts";

interface Call { url: string; init: RequestInit }

/** A fake fetch that records calls and replies with the given status and JSON body. */
function fakeFetch(status: number, body: unknown, calls: Call[] = []): FetchLike {
  return async (url, init) => {
    calls.push({ url, init: init ?? {} });
    return new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  };
}

const REQUEST = {
  profile: { name: "", skills: ["Python"], preferred_role: "", experience_level: "Fresher", location: "", work_preference: "Any", introduction: "", search_query: "" },
  filters: { include_remote: true, experience_levels: [], work_modes: [], roles: [] },
  top_n: 10,
  data_source: "auto",
} as SearchRequest;

test("search posts JSON to /api/search", async () => {
  const calls: Call[] = [];
  const client = createApiClient("", fakeFetch(200, { results: [], matching_jobs: 0, catalog_jobs: 0, data_source: "demo", took_ms: 1 }, calls));
  const response = await client.search(REQUEST);
  assert.equal(response.data_source, "demo");
  assert.equal(calls[0].url, "/api/search");
  assert.equal(calls[0].init.method, "POST");
  assert.deepEqual(JSON.parse(String(calls[0].init.body)), REQUEST);
  assert.equal((calls[0].init.headers as Record<string, string>)["Content-Type"], "application/json");
});

test("base URL handling: trailing slashes and absolute backends", async () => {
  const calls: Call[] = [];
  const client = createApiClient("https://api.example.com//", fakeFetch(200, {}, calls));
  await client.health();
  assert.equal(calls[0].url, "https://api.example.com/api/health");
  assert.equal(calls[0].init.body, undefined);
  assert.equal((calls[0].init.headers as Record<string, string>)["Content-Type"], undefined); // no body, no content type
});

test("meta sends the data source as a query parameter", async () => {
  const calls: Call[] = [];
  await createApiClient("", fakeFetch(200, {}, calls)).meta("demo");
  assert.equal(calls[0].url, "/api/meta?data_source=demo");
});

test("jobDetail encodes the job id safely", async () => {
  const calls: Call[] = [];
  await createApiClient("", fakeFetch(200, {}, calls)).jobDetail("arbeitnow-a/b c?x", "auto");
  assert.equal(calls[0].url, "/api/jobs/arbeitnow-a%2Fb%20c%3Fx?data_source=auto");
});

test("a string detail becomes the error message (HTTP 422 from our own checks)", async () => {
  const client = createApiClient("", fakeFetch(422, { detail: "Enter at least your skills, a preferred role, or a short introduction." }));
  await assert.rejects(client.search(REQUEST), (error: unknown) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 422);
    assert.match(error.message, /Enter at least your skills/);
    return true;
  });
});

test("FastAPI validation errors are summarised", () => {
  const body = { detail: [{ loc: ["body", "top_n"], msg: "Input should be less than or equal to 25", type: "less_than_equal" }] };
  assert.equal(extractErrorMessage(body, 422), "Please check your input. top_n: Input should be less than or equal to 25");
});

test("missing or odd error bodies still give a readable message", () => {
  assert.equal(extractErrorMessage(null, 500), "The request failed (HTTP 500).");
  assert.equal(extractErrorMessage({ detail: "" }, 502), "The request failed (HTTP 502).");
  assert.equal(extractErrorMessage("oops", 400), "The request failed (HTTP 400).");
});

test("503 from the backend keeps its explanation", async () => {
  const client = createApiClient("", fakeFetch(503, { detail: "No live jobs yet. Run: python -m scripts.refresh_jobs" }));
  await assert.rejects(client.meta("live"), /refresh_jobs/);
});

test("a non-JSON error page does not crash the client", async () => {
  const client = createApiClient("", async () => new Response("<html>Bad gateway</html>", { status: 502 }));
  await assert.rejects(client.health(), (error: unknown) => error instanceof ApiError && error.status === 502);
});

test("a network failure becomes a friendly ApiError with status 0", async () => {
  const client = createApiClient("", async () => { throw new TypeError("fetch failed"); });
  await assert.rejects(client.health(), (error: unknown) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 0);
    assert.match(error.message, /Is the backend running/);
    return true;
  });
});

test("an aborted request is re-thrown as an abort, not as an API error", async () => {
  const abort = Object.assign(new Error("aborted"), { name: "AbortError" });
  const client = createApiClient("", async () => { throw abort; });
  await assert.rejects(client.health(), (error: unknown) => isAbortError(error) && !(error instanceof ApiError));
});

test("errorMessage handles any thrown value", () => {
  assert.equal(errorMessage(new Error("boom")), "boom");
  assert.match(errorMessage("weird"), /Something went wrong/);
  assert.match(errorMessage(null), /Something went wrong/);
});
