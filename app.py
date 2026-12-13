"""CareerLens - AI Job Match & Semantic Search (Streamlit app).

Run with:  streamlit run app.py
"""

import streamlit as st

from src import config
from src.components import (
    CUSTOM_CSS,
    DEMO_NOTICE_HTML,
    EMPTY_STATE_HTML,
    HERO_HTML,
    NO_RESULTS_HTML,
    job_card_html,
    live_notice_html,
    pretty_level,
)
from src.data_loader import DataValidationError, load_jobs, parse_skills
from src.embeddings import EmbeddingError, build_job_texts, encode_texts, load_model
from src.evaluation import EvaluationError, load_eval_cases, run_evaluation
from src.job_store import last_refresh_time, load_live_jobs
from src.matcher import (
    CandidateProfile,
    InvalidProfileError,
    JobFilters,
    get_filter_options,
    recommend,
    validate_profile,
)

st.set_page_config(page_title="CareerLens - AI Job Match", page_icon="\U0001F50E", layout="wide")


# --- Cached resources: each is computed once and reused on every rerun ------------------------

@st.cache_data(show_spinner=False)
def cached_jobs():
    """Read and validate jobs.csv once."""
    return load_jobs()


@st.cache_data(show_spinner=False, ttl=600)
def cached_live_jobs():
    """Live jobs from the local database, or None if it does not exist yet (refreshed every 10 minutes)."""
    return load_live_jobs()


@st.cache_resource(show_spinner="Loading the AI model... the first run downloads about 90 MB.")
def cached_model():
    """Load the embedding model once per server process."""
    return load_model()


@st.cache_data(show_spinner="Creating embeddings for the job listings (done once)...")
def cached_job_embeddings(job_texts: tuple[str, ...]):
    """Embed all jobs once. Keyed on the job texts, so editing jobs.csv refreshes it."""
    return encode_texts(cached_model(), list(job_texts))


@st.cache_data(show_spinner="Running the evaluation...")
def cached_evaluation(job_texts: tuple[str, ...], mode: str):
    """Run the labelled queries once per ranking mode ("hybrid" or "semantic")."""
    jobs, _ = cached_jobs()
    cases = load_eval_cases(valid_job_ids=set(jobs["job_id"]))
    weights = config.SEMANTIC_ONLY_WEIGHTS if mode == "semantic" else None
    return run_evaluation(cases, jobs, cached_job_embeddings(job_texts), cached_model(), weights=weights)


# --- Sidebar ---------------------------------------------------------------------------------------

def render_sidebar(options: dict[str, list[str]]):
    """Draw the candidate form and filters. Returns (profile fields, filters, top_n)."""
    with st.sidebar:
        st.markdown("### Candidate profile")
        name = st.text_input("Name (optional)", key="name")
        skills_text = st.text_input(
            "Skills", key="skills", placeholder="Python, SQL, React", help="Separate skills with commas."
        )
        role = st.text_input("Preferred job role", key="role", placeholder="e.g. Frontend Developer")
        experience = st.selectbox(
            "Experience level", config.EXPERIENCE_LEVELS, key="experience", format_func=pretty_level
        )
        location = st.selectbox(
            "Preferred location (also filters results)", ["Any"] + options["locations"], key="location"
        )
        include_remote = st.checkbox(
            "Also show remote jobs", value=True, key="include_remote", disabled=(location == "Any")
        )
        work_pref = st.selectbox(
            "Work preference",
            config.CANDIDATE_WORK_PREFERENCES,
            index=config.CANDIDATE_WORK_PREFERENCES.index("Any"),
            key="work_pref",
        )
        intro = st.text_area(
            "Short introduction",
            key="intro",
            height=100,
            max_chars=config.MAX_INTRO_LENGTH,
            placeholder="A sentence or two about your background and goals.",
        )

        st.divider()
        st.markdown("### Filters")
        st.caption("Leave a filter empty to include everything.")
        experience_filter = st.multiselect(
            "Experience level", options["experience_levels"], key="filter_experience", format_func=pretty_level
        )
        mode_filter = st.multiselect("Work mode", options["work_modes"], key="filter_mode")
        role_filter = st.multiselect("Job role", options["roles"], key="filter_role")
        top_n = st.slider("Number of results", 5, 10, config.DEFAULT_TOP_N, key="top_n")

    fields = {
        "name": name.strip(),
        "skills": parse_skills(skills_text),
        "preferred_role": role.strip(),
        "experience_level": experience,
        "location": "" if location == "Any" else location,
        "work_preference": work_pref,
        "introduction": intro.strip(),
    }
    filters = JobFilters(
        location=fields["location"],
        include_remote=include_remote,
        experience_levels=experience_filter,
        work_modes=mode_filter,
        roles=role_filter,
    )
    return fields, filters, top_n


# --- Results ---------------------------------------------------------------------------------------------

def render_results(results, profile: CandidateProfile) -> None:
    """Draw the recommended job cards."""
    greeting = f"Top matches for {profile.name}" if profile.name else "Top matches for you"
    st.markdown(f"### {greeting}")
    st.caption(f"Showing {len(results)} job(s), best match first.")
    weights = config.RANKING_WEIGHTS

    for rank, job in enumerate(results.to_dict("records"), start=1):
        st.markdown(job_card_html(job, rank), unsafe_allow_html=True)
        with st.expander("How this score was calculated"):
            if job.get("skills_comparable", True):
                st.write(
                    f"**{job['match_score']:.0%}** = "
                    f"semantic {job['semantic_score']:.0%} \u00d7 {weights['semantic']:.0%} + "
                    f"skills overlap {job['skills_score']:.0%} \u00d7 {weights['skills']:.0%} + "
                    f"experience/work-mode fit {job['compatibility_score']:.0%} \u00d7 {weights['compatibility']:.0%}"
                )
            else:  # no skills listed: that part is skipped and its weight shared by the other two
                other = weights["semantic"] + weights["compatibility"]
                st.write(
                    f"**{job['match_score']:.0%}** = "
                    f"semantic {job['semantic_score']:.0%} \u00d7 {weights['semantic'] / other:.0%} + "
                    f"experience/work-mode fit {job['compatibility_score']:.0%} \u00d7 {weights['compatibility'] / other:.0%} "
                    "(skills not compared: the posting lists none)"
                )
            st.caption(f"Raw cosine similarity between your profile and this job: {job['raw_similarity']:.3f}")


def render_how_it_works() -> None:
    weights = config.RANKING_WEIGHTS
    with st.expander("How CareerLens ranks jobs"):
        st.markdown(
            "1. Your profile and every job are converted to **embeddings** (numbers that capture meaning) "
            "with a local `all-MiniLM-L6-v2` model.\n"
            "2. **Cosine similarity** measures how close your profile is to each job, even when the wording differs.\n"
            f"3. The final **match score** blends {weights['semantic']:.0%} semantic similarity, "
            f"{weights['skills']:.0%} skills overlap and {weights['compatibility']:.0%} experience and "
            "work-mode fit.\n\n"
            "No external API is used; everything runs on this machine."
        )


# --- Evaluation tab ------------------------------------------------------------------------------------------

def render_evaluation(job_texts: tuple[str, ...]) -> None:
    """Show Precision@5 for the labelled demo queries."""
    st.markdown("### How good are the results?")
    st.info(
        "This evaluation uses a small, manually labelled demo dataset: a handful of example searches, "
        "each with a hand-picked list of relevant sample jobs. It shows how a search system can be "
        "measured. It is not a real-world benchmark."
    )
    try:
        hybrid = cached_evaluation(job_texts, "hybrid")
        semantic = cached_evaluation(job_texts, "semantic")
    except (EvaluationError, EmbeddingError) as exc:
        st.error(f"Could not run the evaluation: {exc}")
        return

    left, right = st.columns(2)
    left.metric(f"Mean Precision@{hybrid.k}: hybrid ranking", f"{hybrid.mean_precision:.2f}")
    right.metric(f"Mean Precision@{semantic.k}: semantic similarity only", f"{semantic.mean_precision:.2f}")
    st.caption(
        f"Precision@{hybrid.k} = relevant jobs in the top {hybrid.k} \u00f7 {hybrid.k}. "
        "A score of 1.00 means all five top results were relevant."
    )

    st.markdown("#### Hybrid ranking, query by query")
    table = hybrid.per_query.rename(
        columns={
            "case_id": "Case",
            "query": "Search query",
            "relevant_jobs": "Relevant jobs",
            "hits": f"Hits in top {hybrid.k}",
            "precision": f"Precision@{hybrid.k}",
            "top_results": f"Top {hybrid.k} job IDs (* = relevant)",
        }
    )
    st.dataframe(table, hide_index=True)


# --- Page -----------------------------------------------------------------------------------------------------

def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    st.markdown(HERO_HTML, unsafe_allow_html=True)

    # 1. Load data (stop with a clear message if something is wrong).
    try:
        demo_jobs, demo_warnings = cached_jobs()
    except DataValidationError as exc:
        st.error(f"Could not load the job listings: {exc}")
        st.stop()

    # Live jobs (from scripts/refresh_jobs.py) are used when available; the demo set is the fallback.
    live = cached_live_jobs()
    use_live = False
    if live is not None:
        choice = st.sidebar.radio(
            "Job data",
            ["Live jobs", "Demo dataset"],
            key="data_mode",
            help="Live jobs come from public job feeds. The demo set is 80 made-up sample listings.",
        )
        use_live = choice == "Live jobs"
    if use_live:
        jobs, load_warnings = live
        st.markdown(live_notice_html(len(jobs), last_refresh_time()), unsafe_allow_html=True)
    else:
        jobs, load_warnings = demo_jobs, demo_warnings
        st.markdown(DEMO_NOTICE_HTML, unsafe_allow_html=True)
    if load_warnings:
        with st.expander(f"{len(load_warnings)} data warning(s)"):
            for warning in load_warnings:
                st.warning(warning)

    # 2. Load the model and embed the jobs once.
    try:
        model = cached_model()
        job_embeddings = cached_job_embeddings(tuple(build_job_texts(jobs)))
    except EmbeddingError as exc:
        st.error(str(exc))
        st.stop()

    # 3. Inputs: sidebar form, then two tabs in the main area.
    demo_texts = tuple(build_job_texts(demo_jobs))  # the evaluation always uses the frozen demo set
    fields, filters, top_n = render_sidebar(get_filter_options(jobs))
    search_tab, evaluation_tab = st.tabs(["Job search", "Evaluation"])

    with search_tab:
        st.markdown("#### What are you looking for?")
        query = st.text_input(
            "Search",
            key="query",
            label_visibility="collapsed",
            placeholder="e.g. I want to build web applications using React and JavaScript",
        )
        profile = CandidateProfile(search_query=query.strip(), **fields)

        # 4. Search and show results.
        if validate_profile(profile):
            st.markdown(EMPTY_STATE_HTML, unsafe_allow_html=True)
        else:
            try:
                results = recommend(profile, jobs, job_embeddings, model, top_n=top_n, filters=filters)
            except InvalidProfileError as exc:
                st.error(str(exc))
            except (ValueError, EmbeddingError) as exc:
                st.error(f"Something went wrong while searching: {exc}")
            else:
                if results.empty:
                    st.markdown(NO_RESULTS_HTML, unsafe_allow_html=True)
                else:
                    render_results(results, profile)

    with evaluation_tab:
        render_evaluation(demo_texts)

    render_how_it_works()


if __name__ == "__main__":
    main()
