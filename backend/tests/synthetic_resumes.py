"""Generate synthetic test resumes (PDF/DOCX/TXT) for tests + benchmarks.

Synthetic only — no real personal data is committed. fpdf2 (already a
dependency) renders simple one- and two-column PDFs; python-docx builds
DOCX files.
"""

from __future__ import annotations

import io
import random
from datetime import date

from fpdf import FPDF
from docx import Document

FIRST_NAMES = ["Aarav", "Diya", "Rohan", "Priya", "Vikram", "Ananya", "Karthik", "Meera",
               "Rahul", "Sneha", "Arjun", "Isha", "Nikhil", "Pooja", "Siddharth", "Kavya",
               "Aditya", "Riya", "Manish", "Divya", "Sanjay", "Neha", "Varun", "Shreya"]
LAST_NAMES = ["Sharma", "Patel", "Reddy", "Iyer", "Gupta", "Nair", "Singh", "Mehta",
              "Kulkarni", "Rao", "Joshi", "Verma", "Menon", "Das", "Bose", "Chopra"]
CITIES = [("Bengaluru", "Karnataka"), ("Pune", "Maharashtra"), ("Hyderabad", "Telangana"),
          ("Chennai", "Tamil Nadu"), ("Delhi", "Delhi"), ("Mumbai", "Maharashtra"),
          ("Jaipur", "Rajasthan"), ("Kochi", "Kerala")]
SKILL_SETS = {
    "ai": ["Python", "TensorFlow", "PyTorch", "Machine Learning", "Deep Learning", "NLP",
           "Computer Vision", "Pandas", "NumPy", "Scikit-learn", "Docker", "SQL", "Git",
           "FastAPI", "RAG", "LangChain", "MLOps", "Kubernetes"],
    "web": ["JavaScript", "TypeScript", "React", "Next.js", "Node.js", "HTML", "CSS",
            "Tailwind CSS", "PostgreSQL", "MongoDB", "Redis", "Docker", "AWS", "Git",
            "REST APIs", "GraphQL", "Jest", "Figma"],
    "data": ["Python", "SQL", "Pandas", "NumPy", "Tableau", "Power BI", "Statistics",
             "Data Visualization", "Excel", "Spark", "Snowflake", "A/B Testing", "dbt",
             "Machine Learning", "Data Pipelines", "Airflow"],
    "devops": ["Linux", "Docker", "Kubernetes", "Terraform", "AWS", "Jenkins", "GitHub Actions",
               "Prometheus", "Grafana", "Ansible", "Python", "Bash", "CI/CD", "Nginx", "Git"],
}
COMPANIES = ["TechNova Systems", "CloudSprint Labs", "DataWeave Analytics", "Finlytics",
             "Zentro Apps", "BrightStack Software", "QuantaMetrics", "NimbusWorks",
             "OrbitEdge Technologies", "PixelForge Digital"]
UNIVERSITIES = ["Vellore Institute of Technology", "National Institute of Technology Trichy",
                "Anna University", "Delhi Technological University", "BITS Pilani",
                "Jadavpur University", "SRM Institute of Science and Technology"]
PROJECT_NAMES = ["Smart Expense Tracker", "Real-time Chat Platform", "Movie Recommendation Engine",
                 "COVID Data Dashboard", "E-commerce API", "ML Model Serving Platform",
                 "Personal Finance Assistant", "Job Board Aggregator", "IoT Home Monitor",
                 "Language Learning App"]
CERTIFICATIONS = ["AWS Certified Cloud Practitioner", "Google Data Analytics Certificate",
                  "TensorFlow Developer Certificate", "Azure Fundamentals AZ-900",
                  "MongoDB Associate Developer", "DeepLearning.AI Machine Learning"]

BULLETS_AI = [
    "Built a sentiment analysis pipeline processing {n}K reviews/month with {a}% accuracy",
    "Developed RAG-based search over {n}K documents cutting query latency by {d}%",
    "Trained and deployed {k} classification models, improving F1 by {d} points",
    "Automated data ingestion from {k} sources saving {h} hours/week",
    "Fine-tuned transformer models on domain data, reducing error rate by {d}%",
]
BULLETS_WEB = [
    "Developed {k} React features used by {n}K monthly active users",
    "Reduced page load time by {d}% through code splitting and caching",
    "Implemented JWT authentication and RBAC across {k} services",
    "Built reusable component library adopted by {k} teams",
    "Integrated Stripe payments processing {n}K transactions/month",
]
BULLETS_DATA = [
    "Designed ETL pipelines processing {n}M rows daily with {a}% uptime",
    "Built {k} Tableau dashboards adopted by {n} business users",
    "Ran A/B tests increasing conversion by {d}%",
    "Automated weekly reporting saving {h} analyst hours/week",
    "Created churn prediction model with {a}% recall",
]
BULLETS_DEVOPS = [
    "Containerized {k} services cutting deployment time by {d}%",
    "Set up CI/CD pipelines with {a}% build success rate",
    "Reduced infra cost {d}% by right-sizing {n} instances",
    "Implemented monitoring with Prometheus/Grafana across {k} clusters",
    "Automated provisioning with Terraform for {n} environments",
]

BULLET_POOL = {"ai": BULLETS_AI, "web": BULLETS_WEB, "data": BULLETS_DATA, "devops": BULLETS_DEVOPS}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _fmt(n: int) -> str:
    return str(n)


def make_person(rng: random.Random, track: str, fresh_graduate: bool = False) -> dict:
    city, state = rng.choice(CITIES)
    name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
    grad_year = rng.choice([2023, 2024, 2025]) if fresh_graduate else rng.choice([2016, 2018, 2019, 2020, 2021])
    jobs = 0 if fresh_graduate else rng.randint(1, 3)
    experience = []
    year = grad_year + (0 if fresh_graduate else 1)
    for i in range(jobs):
        start_month = rng.randint(1, 12)
        start_year = year + i * 2
        end_year = start_year + rng.randint(1, 2)
        end = "Present" if i == jobs - 1 and rng.random() < 0.6 else f"{rng.choice(MONTHS)} {end_year}"
        experience.append({
            "title": rng.choice(["Software Engineer", "Data Scientist", "ML Engineer",
                                 "Frontend Developer", "DevOps Engineer", "Data Analyst"]),
            "company": rng.choice(COMPANIES),
            "start": f"{MONTHS[start_month - 1]} {start_year}",
            "end": end,
            "bullets": [
                b.format(n=rng.randint(2, 900), k=rng.randint(2, 20), d=rng.randint(10, 70),
                         a=rng.randint(70, 99), h=rng.randint(2, 20))
                for b in rng.sample(BULLET_POOL[track], k=min(3, len(BULLET_POOL[track])))
            ],
        })
    return {
        "name": name,
        "email": f"{name.split()[0].lower()}.{name.split()[1].lower()}@example.com",
        "phone": f"+91 {rng.randint(70000, 99999)} {rng.randint(10000, 99999)}",
        "location": f"{city}, {state}",
        "linkedin": f"linkedin.com/in/{name.split()[0].lower()}{rng.randint(10, 99)}",
        "github": f"github.com/{name.split()[0].lower()}{rng.randint(10, 99)}",
        "skills": SKILL_SETS[track],
        "experience": experience,
        "grad_year": grad_year,
    }


def person_to_text(person: dict, *, summary: bool = True, projects: int = 2,
                   two_column: bool = False) -> str:
    lines: list[str] = [person["name"], person["email"], person["phone"], person["location"],
                        person["linkedin"], person["github"]]
    if summary:
        lines += ["", "PROFESSIONAL SUMMARY",
                  f"Motivated professional with hands-on experience in {', '.join(person['skills'][:4])}."]
    lines += ["", "TECHNICAL SKILLS", ", ".join(person["skills"])]
    lines += ["", "WORK EXPERIENCE"]
    for job in person["experience"]:
        lines.append(f"{job['title']} at {job['company']} | {job['start']} - {job['end']}")
        lines.extend(f"- {b}" for b in job["bullets"])
        lines.append("")
    lines += ["EDUCATION",
              f"B.Tech Computer Science, Sample University - {person['grad_year']}"]
    if projects:
        lines += ["PROJECTS"]
        for i in range(projects):
            pname = PROJECT_NAMES[(hash(person["name"]) + i) % len(PROJECT_NAMES)]
            lines.append(f"{pname}")
            lines.append(f"- Built using {', '.join(person['skills'][:3])}; served 50 users")
            lines.append("")
    lines += ["CERTIFICATIONS", "- " + CERTIFICATIONS[hash(person['name']) % len(CERTIFICATIONS)]]
    return "\n".join(lines)


def _pdf_from_lines(lines: list[str], two_column: bool) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.set_font("Helvetica", size=10)
    if two_column:
        col_w = 88
        left = [l for l in lines]
        half = len(left) // 2
        cols = [left[:half], left[half:]]
        y = 14.0
        for ci, col in enumerate(cols):
            y = 14.0
            x = 12 + ci * (col_w + 8)
            for line in col:
                pdf.set_xy(x, y)
                pdf.multi_cell(col_w, 5, line)
                y = pdf.get_y() + 1.2
    else:
        for line in lines:
            pdf.multi_cell(0, 5, line)
            pdf.ln(0.8)
    return bytes(pdf.output())


def make_pdf(person: dict, *, two_column: bool = False, **kwargs) -> bytes:
    text = person_to_text(person, **kwargs)
    return _pdf_from_lines(text.split("\n"), two_column)


def make_docx(person: dict, **kwargs) -> bytes:
    text = person_to_text(person, **kwargs)
    doc = Document()
    for line in text.split("\n"):
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_txt(person: dict, **kwargs) -> bytes:
    return person_to_text(person, **kwargs).encode("utf-8")
