import type { ApiClient } from "../api/client.ts";
import type { DataSource } from "../api/types.ts";
import type { SearchState } from "../hooks.ts";
import { formatTook } from "../lib/format.ts";
import { JobCard } from "./JobCard.tsx";

interface Props {
  search: SearchState;
  hasInput: boolean;
  weights: Record<string, number>;
  client: ApiClient;
  dataSource: DataSource;
  name: string;
}

/** Shows the right thing for every state: empty, loading, error, no results, results. */
export function ResultsPanel({ search, hasInput, weights, client, dataSource, name }: Props) {
  if (!hasInput) {
    return (
      <div className="empty">
        <h3>Tell CareerLens what you are looking for</h3>
        <p>
          Type a search above, or fill in your skills, preferred role or a short introduction in the sidebar. Your
          recommendations will appear here.
        </p>
      </div>
    );
  }

  if (search.error && !search.data) {
    return (
      <div className="empty error" role="alert">
        <h3>The search did not work</h3>
        <p>{search.error}</p>
        <button type="button" className="primary" onClick={search.retry}>
          Try again
        </button>
      </div>
    );
  }

  if (!search.data) {
    return (
      <div className="empty" role="status" aria-live="polite">
        <h3>Searching…</h3>
        <p>Comparing your profile with the job listings.</p>
      </div>
    );
  }

  const { results, matching_jobs: matching, catalog_jobs: total, took_ms: took } = search.data;
  if (results.length === 0) {
    return (
      <div className="empty">
        <h3>No jobs match these filters</h3>
        <p>Try removing a filter in the sidebar, such as the location or work mode.</p>
      </div>
    );
  }

  return (
    <section aria-label="Recommended jobs" aria-busy={search.loading}>
      <h2>{name.trim() ? `Top matches for ${name.trim()}` : "Top matches for you"}</h2>
      <p className="hint" role="status" aria-live="polite">
        {search.loading ? "Updating results…" : `Showing ${results.length} of ${matching} matching jobs (${total} in total) · ${formatTook(took)}`}
      </p>
      {search.error && <p className="error-text" role="alert">{search.error}</p>}
      <div className={search.loading ? "results loading" : "results"}>
        {results.map((job, index) => (
          <JobCard key={job.job_id} job={job} rank={index + 1} weights={weights} client={client} dataSource={dataSource} />
        ))}
      </div>
    </section>
  );
}
