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
