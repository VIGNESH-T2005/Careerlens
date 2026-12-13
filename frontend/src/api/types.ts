// Types that mirror the FastAPI schemas in backend/schemas.py.

export type ExperienceLevel = "Fresher" | "0-1 years" | "1-3 years" | "3+ years";
export type WorkPreference = "Onsite" | "Hybrid" | "Remote" | "Any";
export type WorkMode = "Onsite" | "Hybrid" | "Remote";
export type DataSource = "auto" | "live" | "demo";

export interface ProfilePayload {
  name: string;
  skills: string[];
  preferred_role: string;
  experience_level: ExperienceLevel;
  location: string;
  work_preference: WorkPreference;
  introduction: string;
  search_query: string;
}

export interface FiltersPayload {
  include_remote: boolean;
  experience_levels: ExperienceLevel[];
  work_modes: WorkMode[];
  roles: string[];
}

export interface SearchRequest {
  profile: ProfilePayload;
  filters: FiltersPayload;
  top_n: number;
  data_source: DataSource;
}

export interface JobSummary {
  job_id: string;
  job_title: string;
  company_name: string;
  location: string;
  work_mode: string;
  experience_level: string;
  employment_type: string;
  required_skills: string[];
  source: string;
  source_url: string;
  posted_at: string;
  attribution: string;
  description_excerpt: string;
}

export interface JobResult extends JobSummary {
  match_score: number;
  semantic_score: number;
  skills_score: number;
  compatibility_score: number;
  raw_similarity: number;
  skills_comparable: boolean; // false when the posting lists no skills
  matching_skills: string[];
  missing_skills: string[];
  extra_skills: string[];
  explanation: string;
}

export interface JobDetail extends JobSummary {
  job_description: string;
}

export interface SearchResponse {
  results: JobResult[];
  matching_jobs: number;
  catalog_jobs: number;
  data_source: string;
  took_ms: number;
}

export interface FilterOptions {
  locations: string[];
  experience_levels: string[];
  work_modes: string[];
  roles: string[];
}

export interface MetaResponse {
  data_source: string;
  job_count: number;
  updated_at: string;
  live_available: boolean;
  warnings: string[];
  filter_options: FilterOptions;
  experience_levels: string[];
  work_preferences: string[];
  ranking_weights: Record<string, number>;
  model: string;
}

export interface HealthResponse {
  status: string;
  model_loaded: boolean;
  startup_error: string;
  live_jobs_available: boolean;
}

export interface EvaluationQuery {
  case_id: string;
  query: string;
  relevant_jobs: number;
  hits: number;
  precision: number;
  top_results: string;
}

export interface EvaluationResponse {
  k: number;
  mean_precision_hybrid: number;
  mean_precision_semantic_only: number;
  queries: EvaluationQuery[];
  note: string;
}
