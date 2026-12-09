"""Turn text into embeddings with a local Sentence Transformers model.

Nothing here depends on Streamlit. The app (Phase 3) wraps these functions with
Streamlit caching so the model loads once and job embeddings are computed once.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from src import config


class EmbeddingError(Exception):
    """Raised when the model cannot be loaded or used."""


def build_job_text(job) -> str:
    """Combine title, required skills and description into one searchable string.

    `job` can be a pandas row or a dict.
    """
    skills = job["skills_list"] if "skills_list" in job else str(job["required_skills"]).split(",")
    skills_text = ", ".join(s.strip() for s in skills if str(s).strip())
    return f"{job['job_title']}. Required skills: {skills_text}. {job['job_description']}"


def build_job_texts(jobs: pd.DataFrame) -> list[str]:
    """One searchable string per job, in the same order as `jobs`."""
    return [build_job_text(job) for job in jobs.to_dict("records")]


@lru_cache(maxsize=1)
def load_model(model_name: str = config.MODEL_NAME):
    """Load the Sentence Transformers model on CPU (cached after the first call).

    The first run downloads about 90 MB and needs internet; later runs use the
    local Hugging Face cache.
    """
    try:
        from sentence_transformers import SentenceTransformer  # imported lazily: it is slow
    except ImportError as exc:
        raise EmbeddingError(
            "The 'sentence-transformers' package is not installed. Run: pip install -r requirements.txt"
        ) from exc
    try:
        return SentenceTransformer(model_name, device="cpu")
    except Exception as exc:  # network, disk or download problems
        raise EmbeddingError(
            f"Could not load the model '{model_name}'. The first run needs an internet "
            f"connection to download it. Details: {exc}"
        ) from exc


def encode_texts(model, texts: list[str], batch_size: int = 32) -> np.ndarray:
    """Encode texts into an (n_texts, dimensions) array of unit-length vectors."""
    if not texts:
        raise EmbeddingError("There is no text to encode.")
    vectors = model.encode(
        list(texts),
        batch_size=batch_size,
        normalize_embeddings=True,  # unit length, so cosine similarity is well behaved
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    return np.asarray(vectors, dtype=np.float32)


def embed_jobs(model, jobs: pd.DataFrame) -> np.ndarray:
    """Embed every job once. Row i of the result belongs to row i of `jobs`."""
    return encode_texts(model, build_job_texts(jobs))


def embed_query(model, text: str) -> np.ndarray:
    """Embed one candidate/search text as a 1-D vector."""
    return encode_texts(model, [text])[0]
