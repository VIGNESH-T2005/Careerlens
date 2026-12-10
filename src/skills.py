"""A skills vocabulary and a simple, rule-based skill extractor.

Used in two places:
  * job ingestion  - to fill `required_skills` for live jobs that only give free text
  * resume parsing - to find a candidate's skills in resume text (Day 2)

It is dictionary matching, not AI: a skill is found only if it is in the
vocabulary below (or one of its listed aliases). Add skills here to extend it.
"""

from __future__ import annotations

import re

# canonical name -> extra spellings that mean the same thing.
# The canonical name itself is always matched too.
SKILL_VOCABULARY: dict[str, list[str]] = {
    # Languages
    "Python": ["python3"],
    "Java": [],
    "JavaScript": ["js", "ecmascript", "es6"],
    "TypeScript": ["ts"],
    "C++": ["cpp"],
    "C#": ["csharp", "c sharp"],
    "Go": ["golang"],
    "Rust": [],
    "Kotlin": [],
    "Swift": [],
    "PHP": [],
    "Ruby": [],
    "Scala": [],
    "Dart": [],
    "SQL": [],
    "Bash": ["shell scripting"],
    "PowerShell": [],
    # Web frontend
    "HTML": ["html5"],
    "CSS": ["css3"],
    "React": ["reactjs", "react.js"],
    "Angular": ["angularjs"],
    "Vue.js": ["vue", "vuejs"],
    "Next.js": ["nextjs"],
    "Redux": [],
    "Tailwind CSS": ["tailwind"],
    "Bootstrap": [],
    "jQuery": [],
    "Responsive Design": [],
    "Accessibility": ["wcag"],
    "Figma": [],
    # Backend and APIs
    "Node.js": ["node", "nodejs"],
    "Express": ["express.js", "expressjs"],
    "Django": [],
    "Flask": [],
    "FastAPI": [],
    "Spring Boot": ["springboot"],
    "ASP.NET": ["asp.net core"],
    ".NET": ["dotnet"],
    "Laravel": [],
    "Ruby on Rails": ["rails"],
    "Hibernate": [],
    "Maven": [],
    "REST APIs": ["rest api", "restful", "rest", "restful apis"],
    "GraphQL": [],
    "Microservices": ["microservice"],
    "Kafka": ["apache kafka"],
    "RabbitMQ": [],
    "Celery": [],
    # Data stores
    "PostgreSQL": ["postgres"],
    "MySQL": [],
    "MongoDB": ["mongo"],
    "Redis": [],
    "SQLite": [],
    "Elasticsearch": ["elastic search"],
    "NoSQL": [],
    "Oracle": [],
    "Snowflake": [],
    "BigQuery": [],
    # Data and AI
    "Pandas": [],
    "NumPy": [],
    "Scikit-learn": ["sklearn", "scikit learn"],
    "TensorFlow": [],
    "PyTorch": [],
    "Keras": [],
    "Machine Learning": ["ml"],
    "Deep Learning": [],
    "NLP": ["natural language processing"],
    "Computer Vision": [],
    "Transformers": ["hugging face"],
    "Embeddings": ["embedding", "text embeddings"],
    "Semantic Search": [],
    "Vector Databases": ["vector database", "vector db"],
    "Sentence Transformers": [],
    "LLM": ["llms", "large language models"],
    "Prompt Engineering": [],
    "LangChain": [],
    "MLOps": [],
    "Feature Engineering": [],
    "Model Evaluation": [],
    "Spark": ["pyspark", "apache spark"],
    "Hadoop": [],
    "Airflow": ["apache airflow"],
    "ETL": [],
    "Data Visualization": ["data visualisation"],
    "Data Modeling": ["data modelling"],
    "Data Warehousing": ["data warehouse"],
    "Power BI": ["powerbi"],
    "Tableau": [],
    "Excel": [],
    "Statistics": ["statistical analysis"],
    "Jupyter": ["jupyter notebook"],
    "Dashboards": [],
    "DAX": [],
    "Google Sheets": [],
    "A/B Testing": ["ab testing", "a/b tests"],
    "Hypothesis Testing": [],
    # DevOps and cloud
    "AWS": ["amazon web services"],
    "Azure": ["microsoft azure"],
    "GCP": ["google cloud"],
    "Docker": [],
    "Kubernetes": ["k8s"],
    "Terraform": [],
    "Ansible": [],
    "Jenkins": [],
    "CI/CD": ["ci cd", "continuous integration"],
    "GitHub Actions": [],
    "GitLab CI": [],
    "Linux": [],
    "Git": [],
    "Prometheus": [],
    "Grafana": [],
    "Nginx": [],
    "Networking": [],
    "Monitoring": [],
    # Testing
    "Pytest": [],
    "JUnit": [],
    "Selenium": [],
    "Cypress": [],
    "Playwright": [],
    "Jest": [],
    "Storybook": [],
    "Webpack": [],
    "Postman": [],
    "API Testing": [],
    "Test Automation": ["automated testing"],
    "Unit Testing": ["unit tests"],
    # Mobile
    "Flutter": [],
    "Android": [],
    "iOS": [],
    "React Native": [],
    "Firebase": [],
    # Security
    "Cybersecurity": ["cyber security", "information security"],
    "Penetration Testing": ["pentesting"],
    "OWASP": [],
    "IAM": [],
    # Computer science and ways of working
    "Data Structures": [],
    "Algorithms": [],
    "System Design": [],
    "Design Patterns": [],
    "OOP": ["object-oriented programming", "object oriented programming"],
    "Agile": [],
    "Scrum": [],
    "JIRA": [],
}

# These words are also ordinary English, so they only count with their exact
# capitalisation ("React" the library, not "react" the verb).
CASE_SENSITIVE_TERMS = {
    "DAX", "React", "Express", "Rust", "Swift", "Go", "Excel", "Spark", "Rails", "Oracle", "Flask",
    "Node", "rest", "vue", "ml", "ts", "js", "mongo", "elasticsearch", "monitoring", "networking",
    "accessibility", "algorithms", "dashboards", "transformers", "snowflake", "express",
}


def _term_pattern(term: str) -> str:
    """Regex for one term: not glued to letters/digits on either side.

    This is why "Java" does not match inside "JavaScript" and "SQL" does not
    match inside "MySQL" or "NoSQL".
    """
    # The second lookbehind stops "js" matching inside "Node.js" (a letter followed by a dot).
    return r"(?<![A-Za-z0-9])(?<![A-Za-z0-9]\.)" + re.escape(term).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9+#])"


def _compile_vocabulary():
    compiled = []  # (canonical, regex)
    for canonical, aliases in SKILL_VOCABULARY.items():
        for term in [canonical, *aliases]:
            flags = 0 if term in CASE_SENSITIVE_TERMS else re.IGNORECASE
            compiled.append((canonical, re.compile(_term_pattern(term), flags)))
    return compiled


_PATTERNS = _compile_vocabulary()


def extract_skills(text: str) -> list[str]:
    """Find vocabulary skills in free text.

    Returns canonical skill names, in the order they first appear, without duplicates.
    """
    if not text:
        return []
    first_position: dict[str, int] = {}
    for canonical, pattern in _PATTERNS:
        match = pattern.search(text)
        if match and (canonical not in first_position or match.start() < first_position[canonical]):
            first_position[canonical] = match.start()
    return sorted(first_position, key=first_position.get)
