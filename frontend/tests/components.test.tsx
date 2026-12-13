import assert from "node:assert/strict";
import { test } from "node:test";
import { renderToStaticMarkup } from "react-dom/server";
import { createApiClient } from "../src/api/client.ts";
import type { EvaluationResponse, JobResult, MetaResponse, SearchResponse } from "../src/api/types.ts";
import { FiltersPanel } from "../src/components/FiltersPanel.tsx";
import { EvaluationTable } from "../src/components/EvaluationView.tsx";
import { JobCard } from "../src/components/JobCard.tsx";
import { DataNotice } from "../src/components/Notice.tsx";
import { ProfileFormView } from "../src/components/ProfileFormView.tsx";
import { ResultsPanel } from "../src/components/ResultsPanel.tsx";
import { EMPTY_FILTERS, EMPTY_FORM } from "../src/lib/profile.ts";

const client = createApiClient("", async () => new Response("{}"));
const WEIGHTS = { semantic: 0.7, skills: 0.2, compatibility: 0.1 };
const noop = () => {};

const JOB: JobResult = {
  job_id: "jobicy-900001",
  job_title: "Senior Backend Engineer",
  company_name: "Example Remote Co",
  location: "Anywhere",
  work_mode: "Remote",
  experience_level: "3+ years",
  employment_type: "Full-time",
  required_skills: ["Python", "FastAPI", "Docker"],
  source: "jobicy",
  source_url: "https://jobicy.com/jobs/900001-senior-backend-engineer",
  posted_at: "2026-12-08T10:00:00+00:00",
  attribution: "Jobs courtesy of Jobicy (https://jobicy.com)",
  description_excerpt: "We are hiring a Senior Backend Engineer to build scalable services.",
  match_score: 0.734,
  semantic_score: 0.8,
  skills_score: 0.5,
  compatibility_score: 1,
  raw_similarity: 0.5312,
  skills_comparable: true,
  matching_skills: ["Python", "Docker"],
  missing_skills: ["FastAPI"],
  extra_skills: ["SQL"],
  explanation: "The job description is a good match for what you described.",
};

const META: MetaResponse = {
  data_source: "live",
  job_count: 5,
  updated_at: "2026-12-10T08:30:00+00:00",
  live_available: true,
  warnings: [],
  filter_options: { locations: ["Berlin", "Chennai"], experience_levels: ["Fresher", "3+ years"], work_modes: ["Onsite", "Remote"], roles: ["Backend Engineer", "Data Analyst"] },
  experience_levels: ["Fresher", "0-1 years", "1-3 years", "3+ years"],
  work_preferences: ["Onsite", "Hybrid", "Remote", "Any"],
  ranking_weights: WEIGHTS,
  model: "sentence-transformers/all-MiniLM-L6-v2",
};

function card(job: JobResult) {
  return renderToStaticMarkup(<JobCard job={job} rank={1} weights={WEIGHTS} client={client} dataSource="auto" />);
}

test("a live job card shows score, skills, reason, source link and credit", () => {
  const html = card(JOB);
  for (const expected of ["Senior Backend Engineer", "Example Remote Co", "73%", "match score", "#1", "3+ years", "Matching skills", "Python", "Missing skills", "FastAPI", "Your other skills", "SQL", "Why this job:", "good match for what you described", "View original on Jobicy", "Posted 8 Dec 2026", "Jobs courtesy of Jobicy", "Read full description", "0.531"]) {
    assert.ok(html.includes(expected), `missing: ${expected}`);
  }
  assert.ok(html.includes('href="https://jobicy.com/jobs/900001-senior-backend-engineer"'));
  assert.ok(html.includes('rel="noopener noreferrer"') && html.includes('target="_blank"'));
  assert.ok(!html.includes("DEMO LISTING"));
  assert.ok(html.includes('role="progressbar"') && html.includes('aria-valuenow="73"') && html.includes("width:73%"));
});

test("a demo card is tagged as a demo and has no link", () => {
  const html = card({ ...JOB, job_id: "DEMO-001", source: "demo", source_url: "", posted_at: "", attribution: "Sample demo listing, not a real job opening." });
  assert.ok(html.includes("DEMO LISTING") && html.includes("Source: Demo"));
  assert.ok(!html.includes("<a "));
});

test("unsafe links are never rendered as hrefs", () => {
  for (const bad of ["javascript:alert(1)", "data:text/html,x", "//evil.example.com", ""]) {
    const html = card({ ...JOB, source_url: bad });
    assert.ok(!html.includes("<a ") && !html.includes("javascript:"), `rendered a link for ${bad}`);
  }
});

test("job text is escaped, so markup in a job cannot run", () => {
  const html = card({ ...JOB, job_title: "<img src=x onerror=alert(1)>", explanation: "a < b & <script>x</script>" });
  assert.ok(!html.includes("<img") && !html.includes("<script>"));
  assert.ok(html.includes("&lt;img") && html.includes("&lt;script&gt;"));
});

test("empty skill lists show a short note", () => {
  const html = card({ ...JOB, matching_skills: [], missing_skills: [] });
  assert.ok(html.includes("None of your listed skills match yet") && html.includes("You have every required skill"));
});

test("the score breakdown shows the weighted parts", () => {
  const html = card(JOB);
  assert.ok(html.includes("Semantic similarity") && html.includes("80% × 70%"));
  assert.ok(html.includes("Skills overlap") && html.includes("50% × 20%"));
});

test("a posting without skills says so instead of contradicting itself", () => {
  const html = card({ ...JOB, required_skills: [], skills_comparable: false, matching_skills: [], missing_skills: [], extra_skills: [] });
  assert.ok(html.includes("does not list specific skills"));
  assert.ok(!html.includes("You have every required skill") && !html.includes("None of your listed skills match yet"));
  assert.ok(html.includes("not compared (no skills listed)"));
  assert.ok(html.includes("80% × 88%") && html.includes("100% × 13%")); // 0.7/0.8 and 0.1/0.8, shown as whole percents
});

// --- results panel states --------------------------------------------------------------------------

const RESPONSE: SearchResponse = { results: [JOB], matching_jobs: 3, catalog_jobs: 5, data_source: "live", took_ms: 42 };

function panel(search: Partial<{ data: SearchResponse | null; loading: boolean; error: string | null }>, hasInput = true, name = "") {
  return renderToStaticMarkup(
    <ResultsPanel search={{ data: null, loading: false, error: null, retry: noop, ...search }} hasInput={hasInput} weights={WEIGHTS} client={client} dataSource="auto" name={name} />,
  );
}

test("results panel: empty state before any input", () => {
  assert.ok(panel({}, false).includes("Tell CareerLens what you are looking for"));
});

test("results panel: searching, error with retry, and no-results states", () => {
  assert.ok(panel({ loading: true }).includes("Searching"));
  const failed = panel({ error: "Cannot reach the CareerLens API." });
  assert.ok(failed.includes("The search did not work") && failed.includes("Cannot reach") && failed.includes("Try again") && failed.includes('role="alert"'));
  assert.ok(panel({ data: { ...RESPONSE, results: [], matching_jobs: 0 } }).includes("No jobs match these filters"));
});

test("results panel: shows results with a summary line and a greeting", () => {
  const html = panel({ data: RESPONSE }, true, " Asha ");
  assert.ok(html.includes("Top matches for Asha") && html.includes("Showing 1 of 3 matching jobs (5 in total)") && html.includes("42 ms"));
  assert.ok(html.includes("Senior Backend Engineer"));
  assert.ok(panel({ data: RESPONSE }).includes("Top matches for you"));
});

test("results panel keeps old results visible while updating, and shows a late error", () => {
  const updating = panel({ data: RESPONSE, loading: true });
  assert.ok(updating.includes("Updating results") && updating.includes("Senior Backend Engineer") && updating.includes("results loading"));
  assert.ok(panel({ data: RESPONSE, error: "Request failed" }).includes("Request failed"));
});

// --- the sidebar ------------------------------------------------------------------------------------------------

test("profile form builds its choices from the API metadata", () => {
  const html = renderToStaticMarkup(<ProfileFormView form={EMPTY_FORM} onChange={noop} meta={META} />);
  for (const expected of ["Candidate profile", "Name (optional)", "Skills", "Separate skills with commas.", "Preferred job role", "0\u20131 years", "3+ years", "Berlin", "Chennai", "Hybrid", "Short introduction"]) {
    assert.ok(html.includes(expected), `missing: ${expected}`);
  }
});

test("filters panel: remote checkbox is disabled until a location is chosen", () => {
  const render = (locationChosen: boolean) =>
    renderToStaticMarkup(<FiltersPanel filters={EMPTY_FILTERS} onChange={noop} options={META.filter_options} locationChosen={locationChosen} topN={10} onTopN={noop} />);
  assert.ok(render(false).includes('disabled=""'));
  assert.ok(!/<input[^>]*disabled/.test(render(true)));
  const html = render(true);
  for (const expected of ["Experience level", "Work mode", "Job role", "Backend Engineer", "Number of results"]) assert.ok(html.includes(expected));
});

test("filters panel shows how many roles are selected", () => {
  const html = renderToStaticMarkup(<FiltersPanel filters={{ ...EMPTY_FILTERS, roles: ["Data Analyst"] }} onChange={noop} options={META.filter_options} locationChosen topN={10} onTopN={noop} />);
  assert.ok(html.includes("Job role (1)"));
});

// --- notices and evaluation ---------------------------------------------------------------------------------------

test("data notice explains live and demo data", () => {
  const live = renderToStaticMarkup(<DataNotice meta={META} />);
  assert.ok(live.includes("Live jobs") && live.includes("Arbeitnow") && live.includes("Jobicy") && live.includes("10 Dec 2026, 08:30 UTC"));
  assert.ok(live.includes('rel="noopener noreferrer"'));
  const demo = renderToStaticMarkup(<DataNotice meta={{ ...META, data_source: "demo" }} />);
  assert.ok(demo.includes("Demo data") && demo.includes("made-up"));
});

test("evaluation table shows both means, every query and the note", () => {
  const report: EvaluationResponse = {
    k: 5,
    mean_precision_hybrid: 0.8889,
    mean_precision_semantic_only: 0.6667,
    queries: [{ case_id: "web-react", query: "I want to build web applications", relevant_jobs: 15, hits: 4, precision: 0.8, top_results: "DEMO-021*, DEMO-026*, DEMO-003" }],
    note: "A small, manually labelled demo set. Not a real-world benchmark.",
  };
  const html = renderToStaticMarkup(<EvaluationTable report={report} />);
  for (const expected of ["Mean Precision@5: hybrid ranking", "0.89", "0.67", "web-react", "I want to build web applications", "0.80", "DEMO-021*", "Not a real-world benchmark"]) {
    assert.ok(html.includes(expected), `missing: ${expected}`);
  }
});
