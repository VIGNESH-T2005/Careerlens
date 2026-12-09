"""Try the real semantic search from the command line (Phase 2 check).

Run from the project root:
    python -m scripts.try_search
    python -m scripts.try_search "I want to build web applications using React and JavaScript"

It prints the top matches plus the spread of raw cosine scores, which helps you
tune SEMANTIC_FLOOR / SEMANTIC_CEILING in src/config.py. Safe to delete later.
"""

import sys
import time

from src import config
from src.data_loader import load_jobs
from src.embeddings import embed_jobs, load_model
from src.matcher import CandidateProfile, build_candidate_text, rank_jobs, score_jobs
from src.embeddings import embed_query

DEFAULT_QUERY = "I want to build web applications using React and JavaScript"


def main(query: str = DEFAULT_QUERY, model=None) -> None:
    jobs, warnings = load_jobs()
    print(f"Loaded {len(jobs)} jobs. Warnings: {warnings or 'none'}")

    start = time.time()
    model = model or load_model()
    print(f"Model ready in {time.time() - start:.1f}s")

    start = time.time()
    job_embeddings = embed_jobs(model, jobs)
    print(f"Embedded jobs {job_embeddings.shape} in {time.time() - start:.1f}s (done once per session)\n")

    profile = CandidateProfile(search_query=query, experience_level="Fresher", work_preference="Any")
    start = time.time()
    candidate_vec = embed_query(model, build_candidate_text(profile))
    scored = score_jobs(profile, jobs, job_embeddings, candidate_vec)
    top = rank_jobs(profile, scored, top_n=5)
    print(f"Search took {time.time() - start:.3f}s for: {query!r}\n")

    for i, job in top.iterrows():
        print(f"{i + 1}. {job['job_title']} - {job['company_name']}  [{job['job_id']}]")
        print(f"   match {job['match_score']:.0%} | raw cosine {job['raw_similarity']:.3f} | semantic {job['semantic_score']:.2f}")
    raw = scored["raw_similarity"]
    print(f"\nRaw cosine over all jobs: min {raw.min():.3f}, mean {raw.mean():.3f}, max {raw.max():.3f}")
    print(f"Calibration range in config: {config.SEMANTIC_FLOOR} -> {config.SEMANTIC_CEILING}")


if __name__ == "__main__":
    main(" ".join(sys.argv[1:]) or DEFAULT_QUERY)
