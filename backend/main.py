"""CareerLens API (FastAPI).

Run from the project root:
    uvicorn backend.main:app --reload --port 8000
Interactive docs: http://localhost:8000/docs

This file only translates HTTP into calls to backend/services.py.
"""

import secrets
from contextlib import asynccontextmanager, contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from backend import services
from backend.schemas import (
    DataSource,
    EvaluationResponse,
    HealthResponse,
    JobDetail,
    MetaResponse,
    RefreshResult,
    SearchRequest,
    SearchResponse,
)
from backend.services import CatalogError, JobCatalog
from backend.settings import Settings
from src.embeddings import EmbeddingError
from src.matcher import CandidateProfile, InvalidProfileError, JobFilters

router = APIRouter()


def get_catalog(request: Request) -> JobCatalog:
    return request.app.state.catalog


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


CatalogDep = Annotated[JobCatalog, Depends(get_catalog)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@contextmanager
def translate_errors():
    """Turn the service layer's exceptions into proper HTTP errors."""
    try:
        yield
    except InvalidProfileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (CatalogError, EmbeddingError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/health", response_model=HealthResponse)
def health(catalog: CatalogDep):
    return catalog.health()


@router.get("/meta", response_model=MetaResponse)
def meta(catalog: CatalogDep, data_source: DataSource = "auto"):
    with translate_errors():
        return services.catalog_meta(catalog, data_source)


@router.post("/search", response_model=SearchResponse)
def search(body: SearchRequest, catalog: CatalogDep):
    profile = CandidateProfile(**body.profile.model_dump())
    filters = JobFilters(
        location=profile.location,
        include_remote=body.filters.include_remote,
        experience_levels=body.filters.experience_levels,
        work_modes=body.filters.work_modes,
        roles=body.filters.roles,
    )
    with translate_errors():
        return services.search_jobs(catalog, profile, filters, body.top_n, body.data_source)


@router.get("/jobs/{job_id}", response_model=JobDetail)
def job_detail(job_id: str, catalog: CatalogDep, data_source: DataSource = "auto"):
    with translate_errors():
        job = services.get_job(catalog, job_id, data_source)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.get("/evaluation", response_model=EvaluationResponse)
def evaluation(catalog: CatalogDep):
    with translate_errors():
        return services.evaluation_report(catalog)


@router.post("/admin/refresh", response_model=list[RefreshResult])
def admin_refresh(
    catalog: CatalogDep,
    settings: SettingsDep,
    force: bool = False,
    x_admin_token: Annotated[str | None, Header()] = None,
):
    """Fetch live jobs. Disabled unless CAREERLENS_ADMIN_TOKEN is set; send it as the X-Admin-Token header."""
    if not settings.admin_token:
        raise HTTPException(status_code=404, detail="Not found.")
    if not x_admin_token or not secrets.compare_digest(x_admin_token.encode(), settings.admin_token.encode()):
        raise HTTPException(status_code=403, detail="Invalid admin token.")
    return services.refresh_live_jobs(catalog, force=force)


def create_app(catalog: JobCatalog | None = None, settings: Settings | None = None) -> FastAPI:
    """Build the application (a function, so tests can inject a fake model and settings)."""
    settings = settings or Settings.from_env()
    catalog = catalog or JobCatalog(db_path=settings.db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.preload_model:
            await run_in_threadpool(catalog.warm_up)  # load the model before the first request
        yield

    app = FastAPI(
        title="CareerLens API",
        version="0.3.0",
        description="Semantic job search and hybrid ranking. Match scores rank relevance; they are not a chance of being hired.",
        lifespan=lifespan,
    )
    app.state.catalog = catalog
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.include_router(router, prefix="/api")
    return app


app = create_app()
