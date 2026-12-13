import type { ApiClient } from "../api/client.ts";
import type { EvaluationResponse } from "../api/types.ts";
import { useAsyncData } from "../hooks.ts";

/** The results table (a plain component so it is easy to test). */
export function EvaluationTable({ report }: { report: EvaluationResponse }) {
  const k = report.k;
  return (
    <>
      <div className="metrics">
        <div className="metric">
          <span>Mean Precision@{k}: hybrid ranking</span>
          <strong>{report.mean_precision_hybrid.toFixed(2)}</strong>
        </div>
        <div className="metric">
          <span>Mean Precision@{k}: semantic similarity only</span>
          <strong>{report.mean_precision_semantic_only.toFixed(2)}</strong>
        </div>
      </div>
      <p className="hint">
        Precision@{k} = relevant jobs in the top {k} ÷ {k}. A score of 1.00 means all {k} top results were relevant.
      </p>

      <h3>Hybrid ranking, query by query</h3>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Case</th>
              <th>Search query</th>
              <th>Relevant jobs</th>
              <th>Hits in top {k}</th>
              <th>Precision@{k}</th>
              <th>Top {k} job IDs (* = relevant)</th>
            </tr>
          </thead>
          <tbody>
            {report.queries.map((row) => (
              <tr key={row.case_id}>
                <td>{row.case_id}</td>
                <td>{row.query}</td>
                <td>{row.relevant_jobs}</td>
                <td>{row.hits}</td>
                <td>{row.precision.toFixed(2)}</td>
                <td className="mono">{row.top_results}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint">{report.note}</p>
    </>
  );
}

/** The Evaluation tab: loads the Precision@5 report from the API. */
export function EvaluationView({ client }: { client: ApiClient }) {
  const report = useAsyncData((signal) => client.evaluation(signal), [client]);

  return (
    <section className="panel wide" aria-labelledby="eval-heading">
      <h2 id="eval-heading">How good are the results?</h2>
      <div className="notice">
        This evaluation uses a small, manually labelled demo dataset: a handful of example searches, each with a
        hand-picked list of relevant sample jobs. It shows how a search system can be measured. It is not a
        real-world benchmark.
      </div>
      {report.loading && !report.data && <p role="status">Running the evaluation…</p>}
      {report.error && (
        <p className="error-text" role="alert">
          Could not run the evaluation: {report.error}{" "}
          <button type="button" className="link-button" onClick={report.reload}>
            Try again
          </button>
        </p>
      )}
      {report.data && <EvaluationTable report={report.data} />}
    </section>
  );
}
