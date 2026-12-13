import type { MetaResponse } from "../api/types.ts";
import { formatDateTime } from "../lib/format.ts";

/** Says where the jobs come from, which matters because demo and live data are very different. */
export function DataNotice({ meta }: { meta: MetaResponse }) {
  if (meta.data_source === "live") {
    const updated = formatDateTime(meta.updated_at);
    return (
      <div className="notice" role="note">
        <strong>Live jobs:</strong> {meta.job_count} English-language tech jobs from public job feeds (
        <a href="https://www.arbeitnow.com" target="_blank" rel="noopener noreferrer">
          Arbeitnow
        </a>{" "}
        and{" "}
        <a href="https://jobicy.com" target="_blank" rel="noopener noreferrer">
          Jobicy
        </a>
        ).{updated && ` Last updated ${updated}.`} Every card links to the original posting. The match score ranks
        relevance; it is not a chance of being hired.
      </div>
    );
  }
  return (
    <div className="notice" role="note">
      <strong>Demo data:</strong> every listing and company here is a made-up sample for this portfolio project, not
      a real job opening. The match score ranks relevance; it is not a chance of being hired.
    </div>
  );
}
