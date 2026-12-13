import assert from "node:assert/strict";
import { test } from "node:test";
import {
  buildSearchRequest,
  EMPTY_FILTERS,
  EMPTY_FORM,
  hasSearchContent,
  LIMITS,
  parseSkills,
  requestKey,
  toggleValue,
} from "../src/lib/profile.ts";

test("parseSkills trims, splits on , ; and newlines, and removes duplicates", () => {
  assert.deepEqual(parseSkills(" Python, sql ; Git\nPYTHON,, "), ["Python", "sql", "Git"]);
  assert.deepEqual(parseSkills(""), []);
});

test("parseSkills enforces the API limits", () => {
  const many = Array.from({ length: 80 }, (_, i) => `skill${i}`).join(",");
  assert.equal(parseSkills(many).length, LIMITS.skills);
  assert.equal(parseSkills("x".repeat(200))[0].length, LIMITS.skill);
});

test("hasSearchContent needs skills, a role, an introduction or a search text", () => {
  assert.equal(hasSearchContent(EMPTY_FORM), false);
  assert.equal(hasSearchContent({ ...EMPTY_FORM, skillsText: " , " }), false);
  assert.equal(hasSearchContent({ ...EMPTY_FORM, skillsText: "Python" }), true);
  assert.equal(hasSearchContent({ ...EMPTY_FORM, preferredRole: "Developer" }), true);
  assert.equal(hasSearchContent({ ...EMPTY_FORM, introduction: "hi" }), true);
  assert.equal(hasSearchContent({ ...EMPTY_FORM, searchQuery: "react jobs" }), true);
});

test("buildSearchRequest returns null for an empty form", () => {
  assert.equal(buildSearchRequest(EMPTY_FORM, EMPTY_FILTERS, 10, "auto"), null);
});

test("buildSearchRequest matches the shape the API expects", () => {
  const form = { ...EMPTY_FORM, name: " Asha ", skillsText: "Python, SQL", location: "Chennai", searchQuery: " backend " };
  const filters = { ...EMPTY_FILTERS, includeRemote: false, experienceLevels: ["Fresher"], workModes: ["Remote"], roles: ["Python Developer"] };
  const request = buildSearchRequest(form, filters, 5, "demo");
  assert.deepEqual(request, {
    profile: {
      name: "Asha",
      skills: ["Python", "SQL"],
      preferred_role: "",
      experience_level: "Fresher",
      location: "Chennai",
      work_preference: "Any",
      introduction: "",
      search_query: "backend",
    },
    filters: { include_remote: false, experience_levels: ["Fresher"], work_modes: ["Remote"], roles: ["Python Developer"] },
    top_n: 5,
    data_source: "demo",
  });
});

test("buildSearchRequest truncates over-long text to the API limits", () => {
  const request = buildSearchRequest({ ...EMPTY_FORM, introduction: "x".repeat(5000), searchQuery: "y".repeat(900) }, EMPTY_FILTERS, 10, "auto");
  assert.equal(request?.profile.introduction.length, LIMITS.intro);
  assert.equal(request?.profile.search_query.length, LIMITS.query);
});

test("requestKey is stable for equal requests and empty for null", () => {
  const a = buildSearchRequest({ ...EMPTY_FORM, skillsText: "Python" }, EMPTY_FILTERS, 10, "auto");
  const b = buildSearchRequest({ ...EMPTY_FORM, skillsText: "Python" }, EMPTY_FILTERS, 10, "auto");
  const c = buildSearchRequest({ ...EMPTY_FORM, skillsText: "Python, SQL" }, EMPTY_FILTERS, 10, "auto");
  assert.equal(requestKey(a), requestKey(b));
  assert.notEqual(requestKey(a), requestKey(c));
  assert.equal(requestKey(null), "");
});

test("toggleValue adds and removes", () => {
  assert.deepEqual(toggleValue(["a"], "b"), ["a", "b"]);
  assert.deepEqual(toggleValue(["a", "b"], "a"), ["b"]);
});
