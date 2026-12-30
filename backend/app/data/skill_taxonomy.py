"""Central skill taxonomy (resume-intelligence Phase 3).

Single source of truth for canonical skill names, their categories and
their aliases. ``app.agents.skill_agent`` derives its legacy exports
(``SKILL_ALIASES``, ``CANONICALForms``, ``CATEGORY_MAP``) from this module,
so every consumer — resume parsing, ATS scoring, job matching, skill-gap
analysis, tailoring — shares one normalization.

Rules
-----
* Canonical names are stable display names (``"JavaScript"``, not ``"js"``).
* Aliases are lowercase keys that normalize to the canonical name.
* ``ambiguous=True`` marks aliases whose expansion depends on context
  (e.g. ``"nlp"``); text scanners may require surrounding evidence before
  treating them as skills.
* Never remove an existing canonical name or alias — only extend.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SkillEntry:
    name: str
    category: str
    aliases: tuple[str, ...] = field(default_factory=tuple)
    ambiguous: bool = False  # aliases need context before counting as evidence


# category ids are stable strings persisted with parsed skills
PROGRAMMING_LANGUAGE = "programming_language"
FRAMEWORK = "framework"
LIBRARY = "library"
DATABASE = "database"
CLOUD = "cloud_platform"
DEVOPS = "devops"
AI_ML = "ai_ml"
DATA_SCIENCE = "data_science"
ANALYTICS = "analytics"
VISUALIZATION = "visualization"
TOOL = "tool"
SOFT_SKILL = "soft_skill"
DOMAIN = "domain"

SKILL_CATEGORIES: tuple[str, ...] = (
    PROGRAMMING_LANGUAGE, FRAMEWORK, LIBRARY, DATABASE, CLOUD, DEVOPS,
    AI_ML, DATA_SCIENCE, ANALYTICS, VISUALIZATION, TOOL, SOFT_SKILL, DOMAIN,
)


def _s(name: str, category: str, *aliases: str, ambiguous: bool = False) -> tuple[str, SkillEntry]:
    return name, SkillEntry(name=name, category=category, aliases=tuple(aliases), ambiguous=ambiguous)


# Canonical registry. Order does not matter; lookups are dict-based.
SKILLS: dict[str, SkillEntry] = dict([
    # --- Programming languages ---
    _s("Python", PROGRAMMING_LANGUAGE, "py", "python3", "cpython"),
    _s("Java", PROGRAMMING_LANGUAGE, "core java", "java8", "java11", "java 8"),
    _s("JavaScript", PROGRAMMING_LANGUAGE, "js", "es6", "ecmascript", "vanilla js", "java script"),
    _s("TypeScript", PROGRAMMING_LANGUAGE, "ts"),
    _s("Go", PROGRAMMING_LANGUAGE, "golang"),
    _s("R", PROGRAMMING_LANGUAGE, "r language", "rlang", ambiguous=True),
    _s("C++", PROGRAMMING_LANGUAGE, "cpp", "c plus plus"),
    _s("C", PROGRAMMING_LANGUAGE, "c language", ambiguous=True),
    _s("C#", PROGRAMMING_LANGUAGE, "csharp", "c sharp", "cs", ambiguous=True),
    _s("SQL", PROGRAMMING_LANGUAGE, "structured query language", "ansi sql"),
    _s("Bash", TOOL, "shell scripting", "shell", "sh", "zsh", "bash scripting"),
    _s("Kotlin", PROGRAMMING_LANGUAGE),
    _s("Swift", PROGRAMMING_LANGUAGE),
    _s("Scala", PROGRAMMING_LANGUAGE),
    _s("PHP", PROGRAMMING_LANGUAGE),
    _s("Ruby", PROGRAMMING_LANGUAGE),
    _s("Rust", PROGRAMMING_LANGUAGE),
    _s("MATLAB", PROGRAMMING_LANGUAGE),
    _s("HTML", TOOL, "html5", "hypertext markup language"),
    _s("CSS", TOOL, "css3", "cascading style sheets"),
    _s("VBA", PROGRAMMING_LANGUAGE),

    # --- Frameworks ---
    _s("React", FRAMEWORK, "react.js", "reactjs", "react js"),
    _s("Next.js", FRAMEWORK, "nextjs", "next js"),
    _s("Vue.js", FRAMEWORK, "vuejs", "vue js", "vue"),
    _s("Angular", FRAMEWORK, "angularjs", "angular.js", "angular 2+"),
    _s("Node.js", FRAMEWORK, "nodejs", "node js", "node"),
    _s("Django", FRAMEWORK, "django rest framework", "drf"),
    _s("FastAPI", FRAMEWORK, "fast api"),
    _s("Flask", FRAMEWORK),
    _s("Express.js", FRAMEWORK, "expressjs", "express js", "express"),
    _s("Spring Boot", FRAMEWORK, "spring", "springboot"),
    _s(".NET", FRAMEWORK, "dotnet", "asp.net", "aspnet", ".net core"),
    _s("Laravel", FRAMEWORK),
    _s("Ruby on Rails", FRAMEWORK, "rails", "ror"),
    _s("Flutter", FRAMEWORK),
    _s("React Native", FRAMEWORK, "react-native"),
    _s("Svelte", FRAMEWORK, "sveltekit"),
    _s("Tailwind CSS", FRAMEWORK, "tailwind", "tailwindcss"),
    _s("Bootstrap", FRAMEWORK),
    _s("GraphQL", LIBRARY, "apollo", "graph ql"),
    _s("REST APIs", LIBRARY, "rest", "restful api", "restful apis", "rest api", "api development", ambiguous=False),
    _s("Microservices", DOMAIN, "micro services", "micro-services"),
    _s("Android Development", DOMAIN, "android", "android sdk"),
    _s("iOS Development", DOMAIN, "ios", "swiftui"),

    # --- Libraries ---
    _s("TensorFlow", LIBRARY, "tf", "tensorflow2", "keras"),
    _s("PyTorch", LIBRARY, "pt", "torch", "pytorch lightning"),
    _s("Scikit-learn", LIBRARY, "sklearn", "scikit", "scikitlearn"),
    _s("Pandas", LIBRARY, "pd", "pandas dataframe"),
    _s("NumPy", LIBRARY, "np", "numpy array"),
    _s("LangChain", LIBRARY, "lang chain"),
    _s("LlamaIndex", LIBRARY, "llama index", "llamaindex"),
    _s("Hugging Face", LIBRARY, "huggingface", "hf transformers"),
    _s("OpenCV", LIBRARY, "cv2"),
    _s("spaCy", LIBRARY, "spacy"),
    _s("NLTK", LIBRARY, "nltk library"),
    _s("PySpark", LIBRARY, "spark dataframe api"),
    _s("Spark", DATA_SCIENCE, "pyspark", "apache spark", "spark sql", "spark streaming"),
    _s("Apache Kafka", TOOL, "kafka"),
    _s("Celery", TOOL, "celery beat", "celery worker"),
    _s("SciPy", LIBRARY, "scipy"),
    _s("XGBoost", LIBRARY, "xg boost", "gradient boosting"),
    _s("LightGBM", LIBRARY, "light gbm"),
    _s("Beautiful Soup", LIBRARY, "beautifulsoup", "bs4"),
    _s("Selenium", TOOL, "selenium webdriver", "selenium automation"),
    _s("Playwright", TOOL),
    _s("Cypress", TOOL),
    _s("JUnit", TOOL),
    _s("Pytest", TOOL, "pytest framework"),
    _s("OpenAI API", AI_ML, "openai", "openai sdk", "gpt api"),

    # --- Databases ---
    _s("PostgreSQL", DATABASE, "postgres", "postgre sql", "postgresql db", "psql"),
    _s("MySQL", DATABASE, "my sql", "mariadb"),
    _s("SQLite", DATABASE, "sqlite3"),
    _s("MongoDB", DATABASE, "mongo", "mongo db"),
    _s("Redis", DATABASE, "redis cache"),
    _s("Elasticsearch", DATABASE, "elastic search", "opensearch"),
    _s("DynamoDB", DATABASE, "dynamo db"),
    _s("Cassandra", DATABASE, "apache cassandra"),
    _s("Snowflake", DATABASE, "snowflake db"),
    _s("BigQuery", DATABASE, "big query", "google bigquery"),
    _s("Oracle DB", DATABASE, "oracle", "oracle database", "pl/sql"),
    _s("SQL Server", DATABASE, "mssql", "ms sql", "sqlserver", "t-sql"),
    _s("Neo4j", DATABASE, "neo4j graph"),
    _s("Pinecone", DATABASE, "pinecone vector db"),
    _s("ChromaDB", DATABASE, "chroma", "chroma db", "chromadb vector store"),
    _s("Supabase", DATABASE),
    _s("Firebase", DATABASE, "google firebase", "firestore"),

    # --- Cloud platforms ---
    _s("AWS", CLOUD, "amazon web services", "ec2", "s3", "lambda", "aws lambda",
       "aws ec2", "aws s3", "cloudformation", "eks", "ecs"),
    _s("Azure", CLOUD, "microsoft azure", "azure devops services", ambiguous=False),
    _s("Google Cloud Platform", CLOUD, "gcp", "google cloud", "gc", ambiguous=True),
    _s("Heroku", CLOUD),
    _s("Vercel", CLOUD),
    _s("Netlify", CLOUD),
    _s("DigitalOcean", CLOUD, "digital ocean"),
    _s("Cloud Computing", CLOUD, "cloud platforms", "cloud architecture"),

    # --- DevOps ---
    _s("Docker", DEVOPS, "containerization", "docker compose", "dockerfile", "docker-compose"),
    _s("Kubernetes", DEVOPS, "k8s", "kubectl", "helm"),
    _s("Git", TOOL, "git version control", "github", "gitlab", "bitbucket"),
    _s("CI/CD", DEVOPS, "ci cd", "continuous integration", "continuous delivery",
       "continuous deployment", "cicd"),
    _s("Jenkins", DEVOPS),
    _s("GitHub Actions", DEVOPS, "gha"),
    _s("Terraform", DEVOPS, "terraform iac", "infrastructure as code", "iac"),
    _s("Ansible", DEVOPS),
    _s("Prometheus", DEVOPS),
    _s("Grafana", DEVOPS),
    _s("Linux", DEVOPS, "unix", "ubuntu", "centos", "debian"),
    _s("Nginx", DEVOPS, "nginx server"),
    _s("Apache Airflow", DEVOPS, "airflow"),
    _s("Datadog", DEVOPS),
    _s("Sentry", DEVOPS),

    # --- AI / ML ---
    _s("Machine Learning", AI_ML, "ml", "machine learning models", ambiguous=True),
    _s("Deep Learning", AI_ML, "neural networks", "neural network", "dnn"),
    _s("Natural Language Processing", AI_ML, "nlp", "text processing", ambiguous=True),
    _s("Computer Vision", AI_ML, "cv", "image processing", "image recognition", ambiguous=True),
    _s("Large Language Models", AI_ML, "llm", "llms", "large language model"),
    _s("RAG", AI_ML, "retrieval augmented generation", "retrieval-augmented generation"),
    _s("Prompt Engineering", AI_ML, "prompt design"),
    _s("AI Agents", AI_ML, "ai agent", "autonomous agents", "agentic ai", "agent workflows"),
    _s("Reinforcement Learning", AI_ML, "rl", "deep rl", ambiguous=True),
    _s("MLOps", AI_ML, "ml ops", "model monitoring"),
    _s("Model Deployment", AI_ML, "model serving", "model deployment pipeline"),
    _s("MLflow", AI_ML, "ml flow"),
    _s("Model Evaluation", AI_ML, "model validation", "cross validation"),
    _s("Feature Engineering", DATA_SCIENCE, "feature selection"),
    _s("Transformers", AI_ML, "transformer models", "attention mechanism"),
    _s("Fine-tuning", AI_ML, "fine tuning", "finetuning", "lora"),
    _s("Embeddings", AI_ML, "vector embeddings", "word embeddings", "sentence embeddings"),
    _s("Vector Databases", AI_ML, "vector database", "vector store", "vector search"),
    _s("Generative AI", AI_ML, "genai", "gen ai", "generative models"),
    _s("Speech Recognition", AI_ML, "asr", "speech to text", "voice recognition"),
    _s("Time Series Analysis", DATA_SCIENCE, "time series", "forecasting", "time-series"),
    _s("Recommender Systems", AI_ML, "recommendation systems", "recommender system", "recommendation engine"),

    # --- Data science / analytics ---
    _s("Statistics", DATA_SCIENCE, "statistical analysis", "probability", "statistical modeling"),
    _s("A/B Testing", ANALYTICS, "ab testing", "split testing", "experimentation"),
    _s("Data Analysis", ANALYTICS, "data analytics", "data insights"),
    _s("Data Pipelines", DATA_SCIENCE, "data pipeline", "etl", "elt", "etl pipelines", "data engineering"),
    _s("Data Modeling", DATA_SCIENCE, "data modelling", "schema design"),
    _s("Data Wrangling", DATA_SCIENCE, "data cleaning", "data munging", "data preprocessing"),
    _s("Big Data", DATA_SCIENCE, "big data analytics", "distributed data"),
    _s("Data Visualization", VISUALIZATION, "data viz", "visualisation"),
    _s("Tableau", VISUALIZATION, "tableau desktop"),
    _s("Power BI", VISUALIZATION, "powerbi", "power bi desktop", "dax"),
    _s("Looker", VISUALIZATION),
    _s("Matplotlib", VISUALIZATION),
    _s("Seaborn", VISUALIZATION),
    _s("Plotly", VISUALIZATION, "plotly dash"),
    _s("Excel", TOOL, "microsoft excel", "advanced excel", "excel vlookup", "pivot tables", "spreadsheets"),
    _s("Jupyter", TOOL, "jupyter notebook", "jupyter notebooks", "colab", "google colab"),
    _s("Databricks", DATA_SCIENCE, "databricks notebook"),
    _s("dbt", DATA_SCIENCE, "data build tool"),
    _s("Segmentation", ANALYTICS, "customer segmentation", "clustering"),

    # --- Tools ---
    _s("Jira", TOOL, "atlassian jira", "jira software"),
    _s("Confluence", TOOL),
    _s("Postman", TOOL, "postman api"),
    _s("Figma", TOOL),
    _s("Slack", TOOL),
    _s("Notion", TOOL),
    _s("Trello", TOOL),
    _s("Agile", TOOL, "agile methodology", "agile methodologies", "scrum", "kanban", "sprint planning"),
    _s("Swagger", TOOL, "openapi spec", "openapi"),
    _s("Web Scraping", TOOL, "web scraping", "scraping", "web crawler", "web crawling"),
    _s("Automation", TOOL, "process automation", "workflow automation", "rpa",
       "robotic process automation"),
    _s("Monitoring", DEVOPS, "application monitoring", "observability", "alerting"),
    _s("Webpack", TOOL, "webpack bundler", "vite", "module bundling"),
    _s("n8n", TOOL),
    _s("Zapier", TOOL),
    _s("Make.com", TOOL, "make com", "integromat"),
    _s("WordPress", TOOL),
    _s("Shopify", TOOL),
    _s("GitLab CI", DEVOPS, "gitlab ci/cd"),

    # --- Soft skills ---
    _s("Communication", SOFT_SKILL, "communication skills", "verbal communication", "written communication"),
    _s("Leadership", SOFT_SKILL, "team leadership", "leading teams", "mentoring"),
    _s("Teamwork", SOFT_SKILL, "collaboration", "cross-functional collaboration", "team player"),
    _s("Problem Solving", SOFT_SKILL, "analytical thinking", "critical thinking", "troubleshooting"),
    _s("Time Management", SOFT_SKILL, "prioritization", "multitasking"),
    _s("Adaptability", SOFT_SKILL, "flexibility", "fast learner", "quick learner"),
    _s("Presentation", SOFT_SKILL, "public speaking", "presentations", "presentation skills"),
    _s("Stakeholder Management", SOFT_SKILL, "stakeholder communication", "client management"),
    _s("Project Management", SOFT_SKILL, "project planning", "pmp"),
    _s("Attention to Detail", SOFT_SKILL, "detail oriented", "detail-oriented"),

    # --- Domain knowledge ---
    _s("System Design", DOMAIN, "distributed systems", "scalability", "high availability", "system architecture"),
    _s("Data Structures", DOMAIN, "dsa", "data structures and algorithms"),
    _s("Algorithms", DOMAIN, "algorithm", "algorithm design"),
    _s("Testing", DOMAIN, "unit testing", "integration testing", "test automation", "qa",
       "quality assurance", "automated testing", "tdd", "test driven development"),
    _s("Security", DOMAIN, "cybersecurity", "application security", "infosec", "owasp"),
    _s("Networking", DOMAIN, "tcp/ip", "dns", "load balancing", "http protocols"),
    _s("Authentication", DOMAIN, "oauth", "oauth2", "jwt", "sso", "rbac"),
    _s("Caching", DOMAIN, "cache invalidation", "cdn", "memcached"),
    _s("UI/UX", DOMAIN, "ui design", "ux design", "user experience", "user interface", "wireframing"),
    _s("Responsive Design", DOMAIN, "mobile-first design", "responsive web design"),
    _s("Accessibility", DOMAIN, "a11y", "wcag", "screen reader support"),
    _s("Performance Optimization", DOMAIN, "web performance", "code optimization", "profiling"),
    _s("Technical Writing", DOMAIN, "documentation", "api documentation"),
    _s("DevOps Culture", DOMAIN, "sre", "site reliability engineering"),
    _s("Blockchain", DOMAIN, "blockchain development", "smart contracts", "web3"),
    _s("IoT", DOMAIN, "internet of things", "embedded systems", "iiot"),
    _s("Healthcare Analytics", DOMAIN, "healthcare data", "clinical data"),
    _s("FinTech", DOMAIN, "financial technology", "payments", "trading systems"),
    _s("E-commerce", DOMAIN, "ecommerce", "online retail"),
    _s("EdTech", DOMAIN, "education technology"),
])


# Lowercase alias -> canonical (includes canonical names themselves).
ALIAS_TO_CANONICAL: dict[str, str] = {}
for _entry in SKILLS.values():
    ALIAS_TO_CANONICAL.setdefault(_entry.name.lower(), _entry.name)
    for _alias in _entry.aliases:
        ALIAS_TO_CANONICAL.setdefault(_alias.lower(), _entry.name)

# Canonical name -> category.
CANONICAL_CATEGORY: dict[str, str] = {e.name: e.category for e in SKILLS.values()}

# Ambiguous alias set (context validation required before counting as skill
# evidence). Only short aliases are ambiguous — full canonical names like
# "Machine Learning" are always safe. Canonical names that are themselves
# ambiguous tokens (R, C, Go) are included via the length rule.
AMBIGUOUS_ALIASES: frozenset[str] = frozenset(
    {alias.lower()
     for entry in SKILLS.values()
     if entry.ambiguous
     for alias in entry.aliases
     if len(alias) <= 4}
    | {entry.name.lower() for entry in SKILLS.values() if entry.ambiguous and len(entry.name) <= 2}
    | {"cv", "gc", "go"}
)

# Multi-token aliases must never match inside a longer word: longest-first.
_CORPUS_ALL: list[str] = sorted(ALIAS_TO_CANONICAL.keys(), key=len, reverse=True)


def normalize_skill(skill_name: str) -> str:
    """Normalize a raw skill string to its canonical name.

    Falls back to the stripped input when unknown (never invents a skill).
    """
    if not skill_name:
        return ""
    text = str(skill_name).strip()
    if not text:
        return ""
    lower = text.lower()
    direct = ALIAS_TO_CANONICAL.get(lower)
    if direct:
        return direct
    # Strip common decorations: trailing dots/versions, surrounding punctuation.
    cleaned = lower.replace(" ", " ")
    for junk in (".js", ".net", "*", "™"):
        if cleaned.endswith(junk) and ALIAS_TO_CANONICAL.get(cleaned[: -len(junk)]):
            return ALIAS_TO_CANONICAL[cleaned[: -len(junk)]]
    cleaned = cleaned.strip(" .,;:()[]")
    if cleaned in ALIAS_TO_CANONICAL:
        return ALIAS_TO_CANONICAL[cleaned]
    return text


def skill_category(canonical_name: str) -> str:
    entry = SKILLS.get(canonical_name)
    return entry.category if entry else "general"


def is_known_skill(name: str) -> bool:
    return normalize_skill(name).lower() in ALIAS_TO_CANONICAL or bool(name) and name in SKILLS
