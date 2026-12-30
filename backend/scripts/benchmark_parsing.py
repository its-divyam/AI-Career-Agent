"""Parsing + ATS benchmark over a synthetic resume dataset.

Generates a representative dataset (single-column, two-column, DOCX, TXT,
fresh graduates, experienced candidates, missing sections, varied
templates), runs the deterministic pipeline (LLM disabled — the local
parser must stand alone) and reports field-level precision / recall / F1
plus ATS determinism checks.

Usage:  python scripts/benchmark_parsing.py [--n 60] [--out benchmark_report.json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.ats_engine import analyze_ats_compatibility
from app.services.extraction import extract_document
from app.services.resume_parser import parse_resume_text
from app.services.resume_validation import apply_validation
from app.services.quality_engine import compute_quality
from tests.synthetic_resumes import (
    make_docx,
    make_pdf,
    make_person,
    make_txt,
    person_to_text,
)

JD = """Senior AI Engineer - TechNova

Requirements:
- 3+ years of experience with Python
- Strong Machine Learning fundamentals
- Hands-on with PyTorch
- Experience with Docker and SQL
- Bachelor's degree in Computer Science

Nice to have:
- Kubernetes
- AWS
- LangChain
"""


def build_dataset(n: int, seed: int = 1234):
    rng = random.Random(seed)
    docs = []
    for i in range(n):
        track = rng.choice(["ai", "web", "data", "devops"])
        fresh = rng.random() < 0.25
        person = make_person(rng, track, fresh_graduate=fresh)
        fmt = rng.choice(["pdf", "pdf2col", "docx", "txt"])
        kwargs = {}
        if rng.random() < 0.2:
            kwargs["summary"] = False  # missing summary variant
        if fmt == "pdf":
            data, ext = make_pdf(person, **kwargs), "pdf"
        elif fmt == "pdf2col":
            data, ext = make_pdf(person, two_column=True, **kwargs), "pdf"
        elif fmt == "docx":
            data, ext = make_docx(person, **kwargs), "docx"
        else:
            data, ext = make_txt(person, **kwargs), "txt"
        docs.append({"person": person, "data": data, "ext": ext, "format": fmt, "fresh": fresh})
    return docs


def _prec_rec(pred: list[str], gold: list[str]) -> tuple[float, float]:
    pred_set, gold_set = set(pred), set(gold)
    tp = len(pred_set & gold_set)
    p = tp / len(pred_set) if pred_set else 0.0
    r = tp / len(gold_set) if gold_set else 0.0
    return p, r


def _f1(p: float, r: float) -> float:
    return 2 * p * r / (p + r) if (p + r) else 0.0


async def run_benchmark(n: int) -> dict:
    docs = build_dataset(n)
    per_field = {
        "name": {"tp": 0, "pred": 0, "gold": 0},
        "email": {"tp": 0, "pred": 0, "gold": 0},
        "phone": {"tp": 0, "pred": 0, "gold": 0},
        "skills": {"tp": 0, "pred": 0, "gold": 0},
        "experience": {"tp": 0, "pred": 0, "gold": 0},
        "education": {"tp": 0, "pred": 0, "gold": 0},
        "projects": {"tp": 0, "pred": 0, "gold": 0},
        "dates": {"tp": 0, "pred": 0, "gold": 0},
    }
    quality_scores: list[float] = []
    extraction_times: list[float] = []
    parse_times: list[float] = []
    ocr_fired = 0

    ats_scores: list[float] = []
    ats_second_pass: list[float] = []

    for doc in docs:
        person = doc["person"]
        t0 = time.perf_counter()
        res = extract_document(doc["data"], doc["ext"])
        extraction_times.append(time.perf_counter() - t0)
        if res.method == "ocr":
            ocr_fired += 1

        t0 = time.perf_counter()
        parsed = await parse_resume_text(res.text, extraction=res, use_llm=False)
        apply_validation(parsed)
        parse_times.append(time.perf_counter() - t0)

        # ---- name ----
        f = per_field["name"]
        if person["name"]:
            f["gold"] += 1
            if parsed.contact.name and parsed.contact.name.lower() == person["name"].lower():
                f["tp"] += 1
                f["pred"] += 1
            elif parsed.contact.name:
                f["pred"] += 1

        # ---- email ----
        f = per_field["email"]
        f["gold"] += 1
        if parsed.contact.email and parsed.contact.email.lower() == person["email"].lower():
            f["tp"] += 1
            f["pred"] += 1
        elif parsed.contact.email:
            f["pred"] += 1

        # ---- phone ----
        f = per_field["phone"]
        f["gold"] += 1
        gold_digits = "".join(c for c in person["phone"] if c.isdigit())
        if parsed.contact.phone:
            f["pred"] += 1
            pred_digits = "".join(c for c in parsed.contact.phone if c.isdigit())
            if gold_digits.endswith(pred_digits) or pred_digits.endswith(gold_digits):
                f["tp"] += 1

        # ---- skills (canonical set) ----
        from app.agents.skill_agent import normalize_skill

        f = per_field["skills"]
        gold_skills = {normalize_skill(s) for s in person["skills"]}
        pred_skills = set(parsed.skills)
        p, r = _prec_rec(sorted(pred_skills), sorted(gold_skills))
        f["tp"] += round(p * len(pred_skills & gold_skills)) if pred_skills else 0
        f["tp"] = f["tp"]  # keep integer accounting below
        f["pred"] += len(pred_skills)
        f["gold"] += len(gold_skills)
        f["_tp_exact"] = f.get("_tp_exact", 0) + len(pred_skills & gold_skills)

        # ---- experience ----
        f = per_field["experience"]
        gold_jobs = person["experience"]
        f["gold"] += len(gold_jobs)
        pred_exp = parsed.experience
        f["pred"] += len(pred_exp)
        for g in gold_jobs:
            for e in pred_exp:
                if (g["company"].split()[0].lower() in (e["company"] or "").lower()
                        or (e["title"] or "").lower() == g["title"].lower()):
                    f["tp"] += 1
                    break

        # ---- dates ----
        f = per_field["dates"]
        for g in gold_jobs:
            f["gold"] += 1
            start_gold = g["start"].split()[-1]
            for e in pred_exp:
                if e.get("start_date") and e["start_date"][:4] == start_gold:
                    f["tp"] += 1
                    f["pred"] += 1
                    break

        # ---- education ----
        f = per_field["education"]
        f["gold"] += 1
        if any("Sample University" in (e["institution"] or "") for e in parsed.education):
            f["tp"] += 1
            f["pred"] += 1
        elif parsed.education:
            f["pred"] += 1

        # ---- projects (generator emits 2 when not suppressed) ----
        f = per_field["projects"]
        f["gold"] += 2
        f["pred"] += len(parsed.projects)
        f["tp"] += min(len(parsed.projects), 2)

        q = compute_quality(parsed, res)
        quality_scores.append(round(q.total, 1))

        a = await analyze_ats_compatibility(parsed.model_dump(), "Senior AI Engineer", JD,
                                            use_llm=False, use_semantic=False)
        ats_scores.append(round(a.total, 1))
        a2 = await analyze_ats_compatibility(parsed.model_dump(), "Senior AI Engineer", JD,
                                             use_llm=False, use_semantic=False)
        ats_second_pass.append(round(a2.total, 1))

    report = {"dataset_size": len(docs), "formats": {}, "ocr_runs": ocr_fired,
              "fields": {}, "ats": {}, "quality": {}, "timings": {}}
    fmt_counts: dict[str, int] = {}
    for d in docs:
        fmt_counts[d["format"]] = fmt_counts.get(d["format"], 0) + 1
    report["formats"] = fmt_counts

    for field, f in per_field.items():
        tp = f.get("_tp_exact", f["tp"])
        precision = tp / f["pred"] if f["pred"] else 0.0
        recall = tp / f["gold"] if f["gold"] else 0.0
        report["fields"][field] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(_f1(precision, recall), 3),
            "predicted": f["pred"], "gold": f["gold"],
        }

    identical = sum(1 for a, b in zip(ats_scores, ats_second_pass) if a == b)
    report["ats"] = {
        "mean": round(statistics.mean(ats_scores), 2),
        "stdev": round(statistics.pstdev(ats_scores), 2),
        "min": min(ats_scores),
        "max": max(ats_scores),
        "determinism_identical_runs": f"{identical}/{len(ats_scores)}",
    }
    report["quality"] = {
        "mean": round(statistics.mean(quality_scores), 2),
        "stdev": round(statistics.pstdev(quality_scores), 2),
        "min": min(quality_scores),
        "max": max(quality_scores),
    }
    report["timings"] = {
        "extraction_ms_mean": round(statistics.mean(extraction_times) * 1000, 1),
        "parse_ms_mean": round(statistics.mean(parse_times) * 1000, 1),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=60)
    parser.add_argument("--out", type=str, default="")
    args = parser.parse_args()

    report = asyncio.run(run_benchmark(args.n))
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)


if __name__ == "__main__":
    main()
