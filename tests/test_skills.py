"""Tests for src/skills.py."""

from src.skills import SKILL_VOCABULARY, extract_skills


def test_finds_common_skills_in_order_of_appearance():
    text = "Experience with Python, SQL and React. We use Node.js, C++ and C#, plus CI/CD on AWS."
    assert extract_skills(text) == ["Python", "SQL", "React", "Node.js", "C++", "C#", "CI/CD", "AWS"]


def test_does_not_match_inside_longer_words():
    assert extract_skills("We use JavaScript and MySQL") == ["JavaScript", "MySQL"]  # not Java, not SQL
    assert extract_skills("NoSQL stores") == ["NoSQL"]


def test_node_js_is_not_also_javascript():
    assert extract_skills("Built services in Node.js") == ["Node.js"]


def test_ordinary_english_words_are_not_skills():
    assert extract_skills("We react quickly and go fast. Please express interest.") == []
    assert extract_skills("Strong Excel skills") == ["Excel"]  # capitalised: the spreadsheet


def test_aliases_map_to_one_canonical_name():
    assert extract_skills("ReactJS, postgres, k8s and sklearn") == ["React", "PostgreSQL", "Kubernetes", "Scikit-learn"]


def test_dotnet_and_aspnet_are_separate():
    assert extract_skills("ASP.NET and .NET developers") == ["ASP.NET", ".NET"]


def test_empty_text_gives_no_skills():
    assert extract_skills("") == []
    assert extract_skills(None) == []


def test_vocabulary_covers_the_demo_dataset_skills():
    # Skill names used in data/jobs.csv should exist in the vocabulary (so live and demo data agree).
    from src.data_loader import load_jobs

    jobs, _ = load_jobs()
    demo_skills = {s for skills in jobs["skills_list"] for s in skills}
    missing = {s for s in demo_skills if s not in SKILL_VOCABULARY}
    # Generic or soft terms that are deliberately not extracted from free text.
    allowed_missing = {"Forecasting", "Play Store", "Reporting", "Stakeholder Communication",
                       "State Management", "Test Cases", "UI Design"}
    assert missing - allowed_missing == set()
