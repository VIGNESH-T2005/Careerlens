import { useState } from "react";
import type { ApiClient } from "../api/client.ts";
import { errorMessage } from "../api/client.ts";
import type { DataSource, JobResult } from "../api/types.ts";
import { formatDate, formatPercent, percentValue, prettyLevel, safeHttpUrl, scoreParts, sourceLabel } from "../lib/format.ts";
import { SkillList } from "./Chips.tsx";

interface Props {
  job: JobResult;
  rank: number;
  weights: Record<string, number>;
  client: ApiClient;
  dataSource: DataSource;
}

type DescriptionState =
  | { status: "closed" }
  | { status: "loading" }
  | { status: "open"; text: string }
  | { status: "error"; message: string };

/** One recommended job: score, skills, the reason, and a link to the original posting. */
export function JobCard({ job, rank, weights, client, dataSource }: Props) {
  const [description, setDescription] = useState<DescriptionState>({ status: "closed" });
  const percent = percentValue(job.match_score);
  const link = safeHttpUrl(job.source_url);
  const isDemo = job.source === "demo";
  const posted = formatDate(job.posted_at);
  const meta = [job.location, job.work_mode, prettyLevel(job.experience_level), job.employment_type];

  async function toggleDescription() {
    if (description.status === "open" || description.status === "loading") {
      setDescription({ status: "closed" });
      return;
    }
    setDescription({ status: "loading" });
    try {
      const detail = await client.jobDetail(job.job_id, dataSource);
      setDescription({ status: "open", text: detail.job_description });
    } catch (error) {
      setDescription({ status: "error", message: errorMessage(error) });
    }
  }

  return (
    <article className="card" aria-label={`${job.job_title} at ${job.company_name}`}>
      <header className="card-head">
        <div>
          <div className="rank">
            #{rank} · {job.job_id}
            {isDemo && " · DEMO LISTING"}
          </div>
          <h3>{job.job_title}</h3>
          <div className="company">{job.company_name}</div>
        </div>
        <div className="score" aria-label={`Match score ${percent} percent`}>
          <strong>{formatPercent(job.match_score)}</strong>
          <small>match score</small>
        </div>
      </header>

      <ul className="meta">
        {meta.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
      <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
        <div style={{ width: `${percent}%` }} />
      </div>

      {job.skills_comparable ? (
        <>
          <SkillList label="Matching skills" skills={job.matching_skills} tone="have" emptyText="None of your listed skills match yet" />
          <SkillList label="Missing skills" skills={job.missing_skills} tone="miss" emptyText="You have every required skill" />
          <SkillList label="Your other skills" skills={job.extra_skills} tone="extra" emptyText="No additional skills listed" limit={6} />
        </>
      ) : (
        <div className="skill-block">
          <div className="label">Skills</div>
          <span className="none">This posting does not list specific skills, so skills could not be compared.</span>
        </div>
      )}

      <p className="why">
        <strong>Why this job:</strong> {job.explanation}
      </p>

      <div className="card-actions">
        <button type="button" className="link-button" onClick={toggleDescription} aria-expanded={description.status === "open"}>
          {description.status === "open" ? "Hide description" : "Read full description"}
        </button>
      </div>
      {description.status === "loading" && <p className="hint">Loading description…</p>}
      {description.status === "error" && <p className="error-text">{description.message}</p>}
      {description.status === "open" ? (
        <div className="description">{description.text}</div>
      ) : (
        description.status === "closed" && <p className="excerpt">{job.description_excerpt}</p>
      )}

      <details className="breakdown">
        <summary>How this score was calculated</summary>
        <table>
          <tbody>
            {scoreParts(job, weights).map((part) => (
              <tr key={part.label}>
                <th scope="row">{part.label}</th>
                <td>{part.skipped ? "not compared (no skills listed)" : `${formatPercent(part.score)} × ${formatPercent(part.weight)}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="hint">Raw cosine similarity: {job.raw_similarity.toFixed(3)}</p>
      </details>

      <footer className="source">
        {link ? (
          <a href={link} target="_blank" rel="noopener noreferrer">
            View original on {sourceLabel(job.source)}
          </a>
        ) : (
          <span>Source: {sourceLabel(job.source)}</span>
        )}
        {posted && <span> · Posted {posted}</span>}
        {job.attribution && <div>{job.attribution}</div>}
      </footer>
    </article>
  );
}
