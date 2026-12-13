"""Request and response shapes for the API (Pydantic validates them automatically)."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

# These must match src/config.py (tests/test_schemas.py checks that they do).
ExperienceLevel = Literal["Fresher", "0-1 years", "1-3 years", "3+ years"]
WorkPreference = Literal["Onsite", "Hybrid", "Remote", "Any"]
WorkMode = Literal["Onsite", "Hybrid", "Remote"]
DataSource = Literal["auto", "live", "demo"]

ShortText = Annotated[str, Field(max_length=80)]
SkillText = Annotated[str, Field(max_length=60)]


class ProfileIn(BaseModel):
    """The candidate form."""

    name: str = Field("", max_length=80)
    skills: list[SkillText] = Field(default_factory=list, max_length=50)
    preferred_role: str = Field("", max_length=100)
    experience_level: ExperienceLevel = "Fresher"
    location: str = Field("", max_length=80)  # preferred city; "" means any
    work_preference: WorkPreference = "Any"
    introduction: str = Field("", max_length=2000)
    search_query: str = Field("", max_length=500)

    @field_validator("skills")
    @classmethod
    def clean_skills(cls, skills: list[str]) -> list[str]:
        """Trim, drop blanks and remove duplicates (ignoring case)."""
        seen, cleaned = set(), []
        for skill in skills:
            skill = skill.strip()
            if skill and skill.lower() not in seen:
                seen.add(skill.lower())
                cleaned.append(skill)
        return cleaned


class FiltersIn(BaseModel):
    """Optional restrictions; an empty list means no restriction."""

    include_remote: bool = True  # when a preferred city is set, also keep remote jobs
    experience_levels: list[ExperienceLevel] = Field(default_factory=list, max_length=4)
    work_modes: list[WorkMode] = Field(default_factory=list, max_length=3)
    roles: list[ShortText] = Field(default_factory=list, max_length=40)


class SearchRequest(BaseModel):
    profile: ProfileIn
    filters: FiltersIn = Field(default_factory=FiltersIn)
    top_n: int = Field(10, ge=1, le=25)
    data_source: DataSource = "auto"


class JobSummary(BaseModel):
    job_id: str
    job_title: str
    company_name: str
    location: str
    work_mode: str
    experience_level: str
    employment_type: str
    required_skills: list[str]
    source: str
    source_url: str
    posted_at: str
    attribution: str
    description_excerpt: str


class JobResult(JobSummary):
    """A job plus how well it matches the candidate."""

    match_score: float
    semantic_score: float
    skills_score: float
    compatibility_score: float
    raw_similarity: float
    skills_comparable: bool = True  # False when the posting lists no skills
    matching_skills: list[str]
    missing_skills: list[str]
    extra_skills: list[str]
    explanation: str


class JobDetail(JobSummary):
    job_description: str


class SearchResponse(BaseModel):
    results: list[JobResult]
    matching_jobs: int
    catalog_jobs: int
    data_source: str
    took_ms: int


class FilterOptions(BaseModel):
    locations: list[str]
    experience_levels: list[str]
    work_modes: list[str]
    roles: list[str]


class MetaResponse(BaseModel):
    data_source: str
    job_count: int
    updated_at: str
    live_available: bool
    warnings: list[str]
    filter_options: FilterOptions
    experience_levels: list[str]
    work_preferences: list[str]
    ranking_weights: dict[str, float]
    model: str


class HealthResponse(BaseModel):
    status: str
    model_loaded: bool
    startup_error: str
    live_jobs_available: bool


class EvaluationQuery(BaseModel):
    case_id: str
    query: str
    relevant_jobs: int
    hits: int
    precision: float
    top_results: str


class EvaluationResponse(BaseModel):
    k: int
    mean_precision_hybrid: float
    mean_precision_semantic_only: float
    queries: list[EvaluationQuery]
    note: str


class RefreshResult(BaseModel):
    source: str
    status: str
    message: str
    kept: int
    inserted: int
    updated: int
