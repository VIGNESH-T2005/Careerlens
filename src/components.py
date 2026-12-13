"""HTML and CSS for the CareerLens interface.

Kept separate from app.py and free of any Streamlit import so it can be unit
tested. Every piece of job/candidate text is HTML-escaped before it is shown.
"""

from __future__ import annotations

from html import escape
from urllib.parse import urlparse

from src import config

CUSTOM_CSS = """
<style>
:root {
    --cl-blue: #4F6BED;
    --cl-purple: #7C5CE6;
    --cl-ink: #1F2340;
    --cl-muted: #6B7194;
    --cl-border: #E3E6F5;
}
.block-container { padding-top: 2rem; max-width: 1100px; }

.cl-hero {
    background: linear-gradient(135deg, #EEF1FF 0%, #F3EEFF 100%);
    border: 1px solid var(--cl-border);
    border-radius: 16px;
    padding: 1.4rem 1.6rem;
    margin-bottom: 1.2rem;
}
.cl-hero h1 {
    margin: 0; font-size: 2rem; padding: 0;
    background: linear-gradient(90deg, var(--cl-blue), var(--cl-purple));
    -webkit-background-clip: text; background-clip: text; color: transparent;
}
.cl-hero p { margin: .35rem 0 0 0; color: var(--cl-muted); font-size: 1rem; }

.cl-notice {
    background: #F4F6FF; border: 1px solid var(--cl-border); border-radius: 10px;
    padding: .6rem .9rem; color: var(--cl-muted); font-size: .85rem; margin-bottom: 1rem;
}

.cl-card {
    background: #FFFFFF; border: 1px solid var(--cl-border); border-radius: 14px;
    padding: 1.1rem 1.25rem; margin: .9rem 0 .2rem 0;
    box-shadow: 0 2px 8px rgba(79, 107, 237, 0.06);
}
.cl-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; flex-wrap: wrap; }
.cl-rank { color: var(--cl-purple); font-weight: 700; font-size: .8rem; letter-spacing: .04em; }
.cl-title { color: var(--cl-ink); font-size: 1.2rem; font-weight: 700; line-height: 1.3; }
.cl-company { color: var(--cl-muted); font-size: .95rem; }
.cl-score {
    text-align: center; min-width: 92px; padding: .35rem .7rem; border-radius: 12px;
    background: linear-gradient(135deg, var(--cl-blue), var(--cl-purple)); color: #FFFFFF;
}
.cl-score b { display: block; font-size: 1.5rem; line-height: 1.2; }
.cl-score small { font-size: .7rem; opacity: .9; }
.cl-meta { color: var(--cl-muted); font-size: .88rem; margin: .6rem 0 .5rem 0; }
.cl-meta span + span::before { content: "\\00b7"; margin: 0 .5rem; }
.cl-bar { height: 6px; background: #EEF0FB; border-radius: 99px; overflow: hidden; margin-bottom: .8rem; }
.cl-bar div { height: 100%; background: linear-gradient(90deg, var(--cl-blue), var(--cl-purple)); border-radius: 99px; }

.cl-label { color: var(--cl-muted); font-size: .75rem; font-weight: 600; text-transform: uppercase; letter-spacing: .05em; margin: .5rem 0 .25rem 0; }
.cl-chip { display: inline-block; padding: .15rem .6rem; margin: 0 .3rem .3rem 0; border-radius: 99px; font-size: .8rem; }
.cl-have { background: #E6F7EE; color: #166B3F; }
.cl-miss { background: #FFF3E0; color: #99530B; }
.cl-extra { background: #EEF1FF; color: #3B4CB8; }
.cl-none { color: var(--cl-muted); font-size: .82rem; font-style: italic; }

.cl-source { margin-top: .6rem; font-size: .8rem; color: var(--cl-muted); }
.cl-source a { color: var(--cl-blue); text-decoration: none; font-weight: 600; }
.cl-source a:hover { text-decoration: underline; }

.cl-why { margin-top: .7rem; padding: .7rem .9rem; background: #F7F8FF; border-left: 3px solid var(--cl-purple); border-radius: 6px; color: var(--cl-ink); font-size: .9rem; }

.cl-empty {
    text-align: center; padding: 2.5rem 1rem; border: 1px dashed #C9CEEB; border-radius: 14px;
    background: #FBFBFF; color: var(--cl-muted);
}
.cl-empty h3 { color: var(--cl-ink); margin-bottom: .3rem; }

@media (max-width: 640px) {
    .cl-hero h1 { font-size: 1.5rem; }
    .cl-title { font-size: 1.05rem; }
}
</style>
"""

HERO_HTML = (
    '<div class="cl-hero"><h1>CareerLens</h1>'
    "<p>AI job match and semantic search. Describe what you want to do, and CareerLens "
    "finds jobs by meaning, not just by matching keywords.</p></div>"
)

DEMO_NOTICE_HTML = (
    '<div class="cl-notice"><b>Demo data:</b> every listing and company here is a made-up sample '
    "for this portfolio project, not a real job opening. The match score ranks relevance; "
    "it is not a chance of being hired.</div>"
)

def live_notice_html(count: int, updated: str = "") -> str:
    """Notice shown above live results: where the jobs come from and how fresh they are."""
    when = f" Last updated {escape(updated[:16].replace('T', ' '))} UTC." if updated else ""
    return (
        '<div class="cl-notice"><b>Live jobs:</b> '
        f"{count} English-language tech jobs from public job feeds (Arbeitnow and Jobicy).{when} "
        "Every card links to the original posting. The match score ranks relevance; "
        "it is not a chance of being hired.</div>"
    )


EMPTY_STATE_HTML = (
    '<div class="cl-empty"><h3>Tell CareerLens what you are looking for</h3>'
    "<p>Type a search above, or fill in your skills, preferred role or a short introduction "
    "in the sidebar. Your recommendations will appear here.</p></div>"
)

NO_RESULTS_HTML = (
    '<div class="cl-empty"><h3>No jobs match these filters</h3>'
    "<p>Try removing a filter in the sidebar, such as the location or work mode.</p></div>"
)


def _chips(skills: list[str], css_class: str, empty_text: str, limit: int = 8) -> str:
    """Render skills as coloured chips (or a short note when the list is empty)."""
    if not skills:
        return f'<span class="cl-none">{escape(empty_text)}</span>'
    html = "".join(f'<span class="cl-chip {css_class}">{escape(str(s))}</span>' for s in skills[:limit])
    if len(skills) > limit:
        html += f'<span class="cl-none">+{len(skills) - limit} more</span>'
    return html


def _safe_link(url) -> str:
    """Return an escaped http(s) URL, or "" for anything else (blocks javascript: links)."""
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return escape(parsed.geturl(), quote=True)
    return ""


def _source_html(job) -> str:
    """The "where did this job come from" line, with a link to the original posting."""
    source = str(job.get("source") or config.DEFAULT_SOURCE).lower()
    name = escape(config.SOURCE_NAMES.get(source, source.title()))
    link = _safe_link(job.get("source_url"))
    if link:
        label = f'<a href="{link}" target="_blank" rel="noopener noreferrer">View original on {name}</a>'
    else:
        label = f"Source: {name}"
    attribution = escape(str(job.get("attribution") or config.SOURCE_ATTRIBUTION.get(source, "")))
    posted = str(job.get("posted_at") or "")[:10]
    posted_html = f" &middot; Posted {escape(posted)}" if posted else ""
    return f'<div class="cl-source">{label}{posted_html}<br>{attribution}</div>'


def _skills_html(job) -> str:
    """The three skill rows, or one note when the posting lists no skills to compare."""
    if not job.get("skills_comparable", True):
        return (
            '<div class="cl-label">Skills</div>'
            '<span class="cl-none">This posting does not list specific skills, so skills could not be compared.</span>'
        )
    return (
        '<div class="cl-label">Matching skills</div>'
        + _chips(job["matching_skills"], "cl-have", "None of your listed skills match yet")
        + '<div class="cl-label">Missing skills</div>'
        + _chips(job["missing_skills"], "cl-miss", "You have every required skill")
        + '<div class="cl-label">Your other skills</div>'
        + _chips(job["extra_skills"], "cl-extra", "No additional skills listed", limit=6)
    )


def pretty_level(level: str) -> str:
    """Show "0-1 years" with a typographic en dash on screen."""
    return level.replace("-", "\u2013")


def job_card_html(job, rank: int) -> str:
    """Build the HTML for one recommended job. `job` is a dict or pandas row."""
    percent = round(float(job["match_score"]) * 100)
    percent = max(0, min(100, percent))
    meta = [job["location"], job["work_mode"], pretty_level(job["experience_level"]), job["employment_type"]]
    meta_html = "".join(f"<span>{escape(str(m))}</span>" for m in meta)
    is_demo = str(job.get("source") or config.DEFAULT_SOURCE).lower() == config.DEFAULT_SOURCE
    rank_tag = " &middot; DEMO LISTING" if is_demo else ""

    # Written as one string with no indentation so Markdown does not treat it as a code block.
    return (
        '<div class="cl-card">'
        '<div class="cl-head">'
        "<div>"
        f'<div class="cl-rank">#{rank} &middot; {escape(str(job["job_id"]))}{rank_tag}</div>'
        f'<div class="cl-title">{escape(str(job["job_title"]))}</div>'
        f'<div class="cl-company">{escape(str(job["company_name"]))}</div>'
        "</div>"
        f'<div class="cl-score"><b>{percent}%</b><small>match score</small></div>'
        "</div>"
        f'<div class="cl-meta">{meta_html}</div>'
        f'<div class="cl-bar"><div style="width:{percent}%"></div></div>'
        + _skills_html(job)
        + f'<div class="cl-why"><b>Why this job:</b> {escape(str(job["explanation"]))}</div>'
        + _source_html(job)
        + "</div>"
    )
