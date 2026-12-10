"""Fetch live jobs from public job feeds and turn them into CareerLens rows.

Sources (both free, no API key; terms checked against each provider's docs):
  * Arbeitnow - https://www.arbeitnow.com/api/job-board-api
  * Jobicy    - https://jobicy.com/api/jobs

Pipeline for every source:  fetch raw JSON -> normalise -> keep English tech jobs -> de-duplicate

Network access is injected (`http_get`), so everything can be tested offline.
Descriptions are stored as plain text only (HTML is stripped), which also means
nothing from a job feed is ever rendered as HTML.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Callable

from src import config
from src.skills import extract_skills


class SourceError(Exception):
    """Raised when a job feed cannot be fetched or returns something unexpected."""


# --- HTTP ----------------------------------------------------------------------------------------

def http_get_json(url: str, params: dict | None = None, timeout: int = config.HTTP_TIMEOUT_SECONDS) -> dict:
    """GET a URL and parse the JSON body. Every failure becomes a SourceError."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(
        url, headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(10_000_001)  # cap the size we are willing to read
    except urllib.error.HTTPError as exc:
        raise SourceError(f"HTTP {exc.code} from {url}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SourceError(f"Could not reach {url}: {exc}") from exc
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SourceError(f"{url} did not return valid JSON") from exc


HttpGet = Callable[..., dict]


# --- Text helpers -----------------------------------------------------------------------------------

class _TextExtractor(HTMLParser):
    """Collects the visible text of an HTML fragment (scripts and styles are skipped)."""

    BLOCK_TAGS = {"p", "br", "li", "ul", "ol", "div", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip_depth += 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip_depth:
            self.parts.append(data)


# Arbeitnow appends a promotional line to every description.
_ARBEITNOW_FOOTER = re.compile(r"Find (?:more )?[^\n]*? on Arbeitnow\s*$", re.IGNORECASE)


def html_to_text(html: str, max_chars: int = config.MAX_DESCRIPTION_CHARS) -> str:
    """Turn an HTML description into clean plain text."""
    if not html:
        return ""
    extractor = _TextExtractor()
    try:
        extractor.feed(html)
        extractor.close()
    except Exception:  # malformed markup: fall back to a crude tag strip
        extractor.parts = [re.sub(r"<[^>]+>", " ", html)]
    text = "".join(extractor.parts)
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    text = _ARBEITNOW_FOOTER.sub("", text).strip()
    return text[:max_chars].rstrip()


_EN_WORDS = set(
    "the and of to a in is for with you your we our on are will as be that this or an at by from have it can "
    "experience team work skills about role join looking ability strong".split()
)
_DE_WORDS = set(
    "der die das und ist nicht mit für sie wir ihre auf den von zum zur im eine einen werden dem bei auch oder "
    "du deine dich uns unser unsere haben sind aus nach über bitte ihr ihren dein deinen mehr wird aufgaben "
    "bringen bieten".split()
)


def looks_english(text: str) -> bool:
    """Rough check that a text is written in English (the embedding model is English-only)."""
    words = re.findall(r"[a-zA-Z']+", (text or "")[:3000].lower())
    if len(words) < 20:
        return False
    english = sum(w in _EN_WORDS for w in words) / len(words)
    german = sum(w in _DE_WORDS for w in words) / len(words)
    return english >= 0.12 and english > 2 * german


_TECH_TITLE = re.compile(
    r"\b(software|developer|programmer|devops|sre|site reliability|full[- ]?stack|front[- ]?end|back[- ]?end|"
    r"web developer|mobile developer|data (analyst|scientist|engineer|analytics)|machine learning|ml engineer|"
    r"ai engineer|artificial intelligence|cloud|platform engineer|qa engineer|test automation|sdet|"
    r"security engineer|cyber ?security|systems? (administrator|engineer)|network engineer|"
    r"engineer(ing)? manager|tech lead|data security|it security)\b",
    re.IGNORECASE,
)
_GENERIC_ENGINEER = re.compile(r"\bengineer\b", re.IGNORECASE)
_NON_TECH_ENGINEER = re.compile(
    r"\b(sales|mechanical|civil|electrical|chemical|field service|process|manufacturing|industrial|"
    r"application|customer|support)\b",
    re.IGNORECASE,
)
_TECH_TAGS = {
    "software development", "it security", "system and network administration", "devops", "data science",
    "data & analytics", "artificial intelligence", "web development", "quality assurance", "machine learning",
    "cloud", "cybersecurity", "backend", "frontend", "mobile development",
}


def is_tech_job(title: str, tags: list[str] | None = None, description: str = "") -> bool:
    """True for software, data, AI, cloud, security and similar roles."""
    title = title or ""
    if _TECH_TITLE.search(title):
        return True
    if _GENERIC_ENGINEER.search(title) and not _NON_TECH_ENGINEER.search(title):
        return True
    if any(str(t).strip().lower() in _TECH_TAGS for t in (tags or [])):
        return True
    return len(extract_skills(description)) >= 4  # many concrete tech skills in the text


# --- Field inference ---------------------------------------------------------------------------------

_SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|lead|principal|staff|head of|architect|manager|director)\b", re.IGNORECASE)
_JUNIOR_TITLE = re.compile(r"\b(junior|jr\.?|entry[- ]level|associate)\b", re.IGNORECASE)
_INTERN_TITLE = re.compile(r"\b(intern|internship|trainee|working student|werkstudent\w*|praktikant\w*|apprentice|graduate)\b", re.IGNORECASE)
_YEARS = re.compile(r"(\d{1,2})\s*(\+)?\s*(?:years?|yrs?|jahre\w*)", re.IGNORECASE)


def _level_from_years(years: int, plus: bool) -> str:
    if years <= 1:
        return "0-1 years"
    if years >= 4 or (years == 3 and plus):
        return "3+ years"
    return "1-3 years"


def infer_experience(title: str, source_level: str = "", job_types: list[str] | None = None, description: str = "") -> str:
    """Map a live job to one of config.EXPERIENCE_LEVELS.

    Priority: seniority words in the title > the source's own level field >
    "N years" in the description > hints in the job types > default "1-3 years".
    """
    title = title or ""
    if _INTERN_TITLE.search(title):
        return "Fresher"
    if _SENIOR_TITLE.search(title):
        return "3+ years"
    if _JUNIOR_TITLE.search(title):
        return "0-1 years"

    level = (source_level or "").strip().lower()
    if level and level != "any":
        if re.search(r"senior|lead|principal|staff|expert", level):
            return "3+ years"
        if re.search(r"intern|trainee|graduate", level):
            return "Fresher"
        if re.search(r"junior|entry", level):
            return "0-1 years"
        if re.search(r"mid|intermediate", level):
            return "1-3 years"

    years = [(int(m.group(1)), bool(m.group(2))) for m in _YEARS.finditer(description or "")]
    years = [(n, plus) for n, plus in years if n <= 20]  # ignore things like "30 days"
    if years:
        years_needed, plus = min(years)  # the lowest number is usually the real minimum
        return _level_from_years(years_needed, plus)

    hints = " ".join(job_types or []).lower()
    if re.search(r"intern|praktik|student", hints):
        return "Fresher"
    if "berufseinstieg" in hints or "entry" in hints:
        return "0-1 years"
    return "1-3 years"


def infer_employment_type(job_types: list[str] | None) -> str:
    """Map messy job-type labels (English or German) to a simple employment type."""
    text = " ".join(job_types or []).lower()
    if re.search(r"intern|praktik", text):
        return "Internship"
    if "student" in text:
        return "Working student"
    if re.search(r"part[- ]?time|teilzeit", text):
        return "Part-time"
    if re.search(r"contract|freelance|befristet", text) and "unbefristet" not in text:
        return "Contract"
    if re.search(r"full[- ]?time|permanent|unbefristet|vollzeit", text):
        return "Full-time"
    return config.DEFAULT_EMPLOYMENT_TYPE


def infer_work_mode(is_remote: bool, text: str) -> str:
    if is_remote:
        return "Remote"
    if re.search(r"\b(hybrid|hybrides|hybrid[- ]work)\b", (text or "").lower()):
        return "Hybrid"
    return "Onsite"


def safe_http_url(url) -> str:
    """Return the URL if it is a plain http(s) link, otherwise an empty string."""
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return parsed.geturl()
    return ""


def _skills_text(skills: list[str]) -> str:
    return ", ".join(skills)


# --- Normalisers (one per source) --------------------------------------------------------------------------

def normalize_arbeitnow(raw: dict) -> dict | None:
    """Convert one Arbeitnow record to a CareerLens row (None if essentials are missing)."""
    try:
        slug = str(raw["slug"]).strip()
        title = str(raw["title"]).strip()
        company = str(raw.get("company_name") or "").strip()
        description = html_to_text(raw.get("description") or "")
        url = safe_http_url(raw.get("url"))
    except (KeyError, TypeError):
        return None
    if not (slug and title and description and url):
        return None

    tags = [str(t) for t in raw.get("tags") or []]
    job_types = [str(t) for t in raw.get("job_types") or []]
    skills = extract_skills(f"{title}\n{description}")
    created = raw.get("created_at")
    try:
        posted = datetime.fromtimestamp(int(created), timezone.utc).isoformat() if created else ""
    except (TypeError, ValueError, OverflowError, OSError):
        posted = ""
    return {
        "job_id": f"arbeitnow-{slug}",
        "job_title": title,
        "company_name": company,
        "job_description": description,
        "required_skills": _skills_text(skills),
        "experience_level": infer_experience(title, "", job_types, description),
        "location": str(raw.get("location") or "").strip(),
        "work_mode": infer_work_mode(bool(raw.get("remote")), f"{title} {description}"),
        "employment_type": infer_employment_type(job_types),
        "source": "arbeitnow",
        "source_url": url,
        "posted_at": posted,
        "attribution": config.SOURCE_ATTRIBUTION["arbeitnow"],
        "_tags": tags,  # used for filtering only; not stored
    }


def normalize_jobicy(raw: dict) -> dict | None:
    """Convert one Jobicy record to a CareerLens row (None if essentials are missing)."""
    try:
        job_id = str(raw["id"]).strip()
        title = str(raw["jobTitle"]).strip()
        company = str(raw.get("companyName") or "").strip()
        description = html_to_text(raw.get("jobDescription") or raw.get("jobExcerpt") or "")
        url = safe_http_url(raw.get("url"))
    except (KeyError, TypeError):
        return None
    if not (job_id and title and description and url):
        return None

    job_types = [str(t) for t in raw.get("jobType") or []]
    industries = [str(t) for t in raw.get("jobIndustry") or []]
    skills = extract_skills(f"{title}\n{description}")
    geo = str(raw.get("jobGeo") or "").strip()
    return {
        "job_id": f"jobicy-{job_id}",
        "job_title": title,
        "company_name": company,
        "job_description": description,
        "required_skills": _skills_text(skills),
        "experience_level": infer_experience(title, str(raw.get("jobLevel") or ""), job_types, description),
        "location": geo or "Anywhere",
        "work_mode": "Remote",  # Jobicy lists remote jobs only
        "employment_type": infer_employment_type(job_types),
        "source": "jobicy",
        "source_url": url,
        "posted_at": str(raw.get("pubDate") or ""),
        "attribution": config.SOURCE_ATTRIBUTION["jobicy"],
        "_tags": industries,
    }


NORMALIZERS = {"arbeitnow": normalize_arbeitnow, "jobicy": normalize_jobicy}


# --- Fetchers --------------------------------------------------------------------------------------------------

def fetch_arbeitnow(
    http_get: HttpGet = http_get_json, pages: int = config.ARBEITNOW_PAGES, sleep=time.sleep
) -> list[dict]:
    """Download up to `pages` pages of Arbeitnow jobs (newest first)."""
    records: list[dict] = []
    for page in range(1, max(pages, 1) + 1):
        payload = http_get(config.ARBEITNOW_URL, {"page": page})
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise SourceError("Arbeitnow returned an unexpected response (no 'data' list).")
        if not data:
            break
        records.extend(item for item in data if isinstance(item, dict))
        links = payload.get("links")
        if isinstance(links, dict) and "next" in links and not links["next"]:
            break
        if page < pages:
            sleep(1)  # be polite between pages
    return records


def fetch_jobicy(
    http_get: HttpGet = http_get_json,
    industries: list[str] | None = None,
    max_pages: int = config.JOBICY_MAX_PAGES,
    sleep=time.sleep,
) -> list[dict]:
    """Download current Jobicy jobs for each industry (the API only exposes the last 7 days)."""
    records: list[dict] = []
    for industry in industries or config.JOBICY_INDUSTRIES:
        params: dict = {"count": 100, "industry": industry}
        for _ in range(max(max_pages, 1)):
            payload = http_get(config.JOBICY_URL, params)
            if not isinstance(payload, dict) or payload.get("success") is False:
                message = payload.get("error", "unexpected response") if isinstance(payload, dict) else "unexpected response"
                raise SourceError(f"Jobicy error: {message}")
            jobs = payload.get("jobs")
            if not isinstance(jobs, list):
                raise SourceError("Jobicy returned an unexpected response (no 'jobs' list).")
            records.extend(item for item in jobs if isinstance(item, dict))
            cursor = payload.get("nextCursor")
            if not cursor or not payload.get("hasMore", True):
                break
            params = {**params, "cursor": cursor}
            sleep(1)
        sleep(1)
    return records


FETCHERS = {"arbeitnow": fetch_arbeitnow, "jobicy": fetch_jobicy}


# --- Processing ----------------------------------------------------------------------------------------------------

@dataclass
class ProcessStats:
    fetched: int = 0
    malformed: int = 0
    not_english: int = 0
    not_tech: int = 0
    duplicates: int = 0
    kept: int = 0

    def summary(self) -> str:
        return (
            f"fetched {self.fetched}, kept {self.kept} "
            f"(dropped: {self.not_tech} not tech, {self.not_english} not English, "
            f"{self.duplicates} duplicates, {self.malformed} malformed)"
        )


def process_raw(source: str, raw_records: list[dict]) -> tuple[list[dict], ProcessStats]:
    """Normalise raw records and keep English tech jobs, collapsing duplicates.

    Duplicates are jobs with the same company and title (some employers post one
    job once per city); the first one is kept.
    """
    normalize = NORMALIZERS[source]
    stats = ProcessStats(fetched=len(raw_records))
    kept: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for raw in raw_records:
        job = normalize(raw)
        if job is None:
            stats.malformed += 1
            continue
        if not looks_english(job["job_description"]):
            stats.not_english += 1
            continue
        if not is_tech_job(job["job_title"], job.pop("_tags", []), job["job_description"]):
            stats.not_tech += 1
            continue
        key = (job["company_name"].lower(), re.sub(r"\s+", " ", job["job_title"].lower()))
        if key in seen:
            stats.duplicates += 1
            continue
        seen.add(key)
        kept.append(job)
    stats.kept = len(kept)
    return kept, stats


def fetch_and_process(source: str, http_get: HttpGet = http_get_json, **fetch_options) -> tuple[list[dict], ProcessStats]:
    """Fetch one source and return (clean jobs, stats)."""
    if source not in FETCHERS:
        raise SourceError(f"Unknown job source: {source}")
    raw = FETCHERS[source](http_get, **fetch_options)
    return process_raw(source, raw)
