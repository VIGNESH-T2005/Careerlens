import type { JobResult } from "../api/types.ts";

/** 0.734 -> 73 (always a whole number between 0 and 100). */
export function percentValue(score: number): number {
  if (!Number.isFinite(score)) return 0;
  return Math.max(0, Math.min(100, Math.round(score * 100)));
}

export function formatPercent(score: number): string {
  return `${percentValue(score)}%`;
}

/** "0-1 years" -> "0–1 years" (a typographic en dash). */
export function prettyLevel(level: string): string {
  return level.replace(/-/g, "\u2013");
}

/** Only plain http(s) links are ever used as href, which blocks javascript: and data: URLs. */
export function safeHttpUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-12-08T10:00:00+00:00" -> "8 Dec 2026" (UTC); "" for anything that is not a date. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

/** Like formatDate but with the time, for "last updated". */
export function formatDateTime(iso: string | null | undefined): string {
  const day = formatDate(iso);
  if (!day) return "";
  const date = new Date(iso as string);
  const hh = String(date.getUTCHours()).padStart(2, "0");
  const mm = String(date.getUTCMinutes()).padStart(2, "0");
  return `${day}, ${hh}:${mm} UTC`;
}

const SOURCE_NAMES: Record<string, string> = { demo: "Demo", arbeitnow: "Arbeitnow", jobicy: "Jobicy" };

export function sourceLabel(source: string): string {
  if (SOURCE_NAMES[source]) return SOURCE_NAMES[source];
  return source ? source.charAt(0).toUpperCase() + source.slice(1) : "Unknown";
}

export interface ScorePart {
  label: string;
  score: number; // 0-1
  weight: number; // 0-1 (0 when the part was skipped)
  skipped?: boolean;
}

/** The three parts of the match score, so the UI can show how it was calculated. */
export function scoreParts(job: JobResult, weights: Record<string, number>): ScorePart[] {
  const semantic = weights.semantic ?? 0.7;
  const skills = weights.skills ?? 0.2;
  const fit = weights.compatibility ?? 0.1;
  if (job.skills_comparable === false) {
    // The posting lists no skills, so that part is skipped and its weight is shared by the other two.
    const other = semantic + fit || 1;
    return [
      { label: "Semantic similarity", score: job.semantic_score, weight: semantic / other },
      { label: "Skills overlap", score: 0, weight: 0, skipped: true },
      { label: "Experience and work-mode fit", score: job.compatibility_score, weight: fit / other },
    ];
  }
  return [
    { label: "Semantic similarity", score: job.semantic_score, weight: semantic },
    { label: "Skills overlap", score: job.skills_score, weight: skills },
    { label: "Experience and work-mode fit", score: job.compatibility_score, weight: fit },
  ];
}

export function formatTook(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}
