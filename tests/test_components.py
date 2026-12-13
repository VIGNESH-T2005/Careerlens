"""Tests for src/components.py (HTML for the job cards)."""

from src.components import job_card_html, pretty_level

JOB = {
    "job_id": "DEMO-001",
    "job_title": "Python Developer",
    "company_name": "Acme (Demo)",
    "location": "Chennai",
    "work_mode": "Hybrid",
    "experience_level": "0-1 years",
    "employment_type": "Full-time",
    "match_score": 0.734,
    "matching_skills": ["Python", "SQL"],
    "missing_skills": ["Docker"],
    "extra_skills": [],
    "explanation": "It is a good match.",
}


def test_card_shows_the_key_fields():
    html = job_card_html(JOB, rank=1)
    for expected in ["Python Developer", "Acme (Demo)", "Chennai", "Hybrid", "0\u20131 years", "73%", "match score", "#1", "DEMO LISTING"]:
        assert expected in html
    assert "Python" in html and "Docker" in html and "It is a good match." in html


def test_card_escapes_html_in_text_fields():
    html = job_card_html({**JOB, "job_title": "<script>alert(1)</script>", "explanation": "a < b & c"}, rank=2)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html and "a &lt; b &amp; c" in html


def test_card_has_no_indented_lines_or_blank_lines():
    # Markdown turns indented lines into code blocks, so the card must be flat.
    html = job_card_html(JOB, rank=1)
    assert "\n" not in html


def test_empty_skill_lists_show_a_note():
    html = job_card_html({**JOB, "matching_skills": [], "missing_skills": []}, rank=1)
    assert "None of your listed skills match yet" in html
    assert "You have every required skill" in html


def test_score_is_clamped_to_0_100():
    assert "100%" in job_card_html({**JOB, "match_score": 1.7}, rank=1)
    assert "0%" in job_card_html({**JOB, "match_score": -0.2}, rank=1)


def test_pretty_level_uses_en_dash():
    assert pretty_level("1-3 years") == "1\u20133 years"
    assert pretty_level("Fresher") == "Fresher"


# --- source line and links (live jobs) ------------------------------------------------------------

LIVE_JOB = {
    **JOB,
    "job_id": "jobicy-900001",
    "source": "jobicy",
    "source_url": "https://jobicy.com/jobs/900001-senior-backend-engineer",
    "posted_at": "2026-12-08T10:00:00+00:00",
    "attribution": "Jobs courtesy of Jobicy (https://jobicy.com)",
}


def test_live_card_links_to_the_original_and_credits_the_source():
    html = job_card_html(LIVE_JOB, rank=1)
    assert 'href="https://jobicy.com/jobs/900001-senior-backend-engineer"' in html
    assert 'target="_blank"' in html and 'rel="noopener noreferrer"' in html
    assert "View original on Jobicy" in html
    assert "Jobs courtesy of Jobicy" in html and "Posted 2026-12-08" in html
    assert "DEMO LISTING" not in html  # only demo jobs carry that tag


def test_demo_card_has_no_link_and_keeps_the_demo_tag():
    html = job_card_html(JOB, rank=1)  # JOB has no source fields: treated as demo
    assert "DEMO LISTING" in html and "<a " not in html
    assert "Source: Demo" in html


def test_unsafe_links_are_not_rendered():
    for bad in ["javascript:alert(1)", "data:text/html,<script>", "//evil.example.com", ""]:
        html = job_card_html({**LIVE_JOB, "source_url": bad}, rank=1)
        assert "<a " not in html and "javascript:" not in html


def test_link_and_attribution_text_are_escaped():
    html = job_card_html({**LIVE_JOB, "source_url": 'https://x.example/a"onmouseover="alert(1)', "attribution": "<b>hi</b>"}, rank=1)
    assert 'onmouseover="alert' not in html and "&lt;b&gt;" in html


def test_live_notice_mentions_sources_and_count():
    from src.components import live_notice_html

    html = live_notice_html(42, "2026-12-10T08:30:00+00:00")
    assert "42" in html and "Arbeitnow" in html and "Jobicy" in html and "2026-12-10 08:30" in html
    assert "made-up" not in html


def test_card_for_a_posting_without_skills_does_not_contradict_itself():
    html = job_card_html({**LIVE_JOB, "skills_comparable": False, "matching_skills": [], "missing_skills": []}, rank=1)
    assert "does not list specific skills" in html
    assert "You have every required skill" not in html and "None of your listed skills match yet" not in html
