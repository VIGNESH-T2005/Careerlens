import assert from "node:assert/strict";
import { test } from "node:test";
import type { JobResult } from "../src/api/types.ts";
import {
  formatDate,
  formatDateTime,
  formatPercent,
  formatTook,
  percentValue,
  prettyLevel,
  safeHttpUrl,
  scoreParts,
  sourceLabel,
} from "../src/lib/format.ts";

test("percentValue rounds and clamps to 0-100", () => {
  assert.equal(percentValue(0.734), 73);
  assert.equal(percentValue(1.7), 100);
  assert.equal(percentValue(-0.2), 0);
  assert.equal(percentValue(Number.NaN), 0);
  assert.equal(formatPercent(0.5), "50%");
});

test("prettyLevel uses an en dash", () => {
  assert.equal(prettyLevel("0-1 years"), "0\u20131 years");
  assert.equal(prettyLevel("3+ years"), "3+ years");
  assert.equal(prettyLevel("Fresher"), "Fresher");
});

test("safeHttpUrl accepts only http(s) links", () => {
  assert.equal(safeHttpUrl("https://jobicy.com/jobs/1"), "https://jobicy.com/jobs/1");
  assert.equal(safeHttpUrl("http://example.com"), "http://example.com/");
  for (const bad of ["javascript:alert(1)", "data:text/html,<b>x</b>", "ftp://example.com", "//evil.example", "not a url", "", null, undefined]) {
    assert.equal(safeHttpUrl(bad), null, `should reject ${String(bad)}`);
  }
});

test("formatDate and formatDateTime use UTC and ignore bad input", () => {
  assert.equal(formatDate("2026-12-08T10:00:00+00:00"), "8 Dec 2026");
  assert.equal(formatDateTime("2026-12-10T08:30:00+00:00"), "10 Dec 2026, 08:30 UTC");
  assert.equal(formatDate(""), "");
  assert.equal(formatDate("garbage"), "");
  assert.equal(formatDateTime(undefined), "");
});

test("sourceLabel names known sources and tolerates unknown ones", () => {
  assert.equal(sourceLabel("arbeitnow"), "Arbeitnow");
  assert.equal(sourceLabel("demo"), "Demo");
  assert.equal(sourceLabel("newsite"), "Newsite");
  assert.equal(sourceLabel(""), "Unknown");
});

test("scoreParts lists the three weighted components", () => {
  const job = { semantic_score: 0.8, skills_score: 0.5, compatibility_score: 1 } as JobResult;
  const parts = scoreParts(job, { semantic: 0.7, skills: 0.2, compatibility: 0.1 });
  assert.deepEqual(parts.map((p) => p.weight), [0.7, 0.2, 0.1]);
  assert.deepEqual(parts.map((p) => p.score), [0.8, 0.5, 1]);
  const total = parts.reduce((sum, p) => sum + p.score * p.weight, 0);
  assert.ok(Math.abs(total - 0.76) < 1e-9);
});

test("formatTook switches to seconds", () => {
  assert.equal(formatTook(42.4), "42 ms");
  assert.equal(formatTook(1500), "1.5 s");
});

test("scoreParts skips the skills part for postings that list no skills", () => {
  const job = { semantic_score: 0.8, skills_score: 0, compatibility_score: 1, skills_comparable: false } as JobResult;
  const parts = scoreParts(job, { semantic: 0.7, skills: 0.2, compatibility: 0.1 });
  assert.deepEqual(parts.map((p) => p.skipped ?? false), [false, true, false]);
  assert.equal(parts[1].weight, 0);
  const total = parts.reduce((sum, p) => sum + p.score * p.weight, 0);
  assert.ok(Math.abs(total - (0.7 * 0.8 + 0.1 * 1) / 0.8) < 1e-9); // same maths as the backend
  assert.ok(Math.abs(parts.reduce((sum, p) => sum + p.weight, 0) - 1) < 1e-9);
});
