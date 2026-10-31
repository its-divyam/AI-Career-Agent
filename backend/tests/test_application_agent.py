"""Unit tests for the application drafting agent (template path; no network)."""

import pytest

import app.agents.application_agent as agent


JOB = {
    "title": "AI Engineer",
    "company": "Acme",
    "raw_description": "We need Python and Docker experience.",
    "structured_requirements": {"skills": ["Python", "Docker", "PyTorch"]},
}

RESUME = {
    "name": "Divyam Garg",
    "skills": ["JavaScript", "Docker", "Python", "Excel"],
    "experience": [{"company": "OldCo", "role": "Intern", "dates": "2024"}],
    "projects": [{"name": "chatbot"}],
    "education": [{"degree": "BCA"}],
}


def test_tailor_resume_reorders_but_never_edits_experience():
    tailored = agent.tailor_resume(RESUME, ["Python", "Docker", "PyTorch"])
    assert tailored["skills"][:2] == ["Docker", "Python"]
    assert set(tailored["skills"]) == set(RESUME["skills"])
    # Fabrication guard: experience/education byte-identical to the original.
    assert tailored["experience"] == RESUME["experience"]
    assert tailored["education"] == RESUME["education"]
    assert "Python" in tailored["summary"]


def test_template_cover_letter_uses_real_facts_only():
    letter = agent.template_cover_letter(JOB, RESUME)
    assert "AI Engineer" in letter
    assert "Acme" in letter
    assert "Python" in letter and "Docker" in letter
    assert "Divyam Garg" in letter
    # Must not invent a employer/degree not present in the resume facts.
    assert "Google" not in letter


async def test_generate_draft_falls_back_to_template_when_llm_down(monkeypatch):
    async def boom(job, resume):
        raise RuntimeError("ollama offline")

    monkeypatch.setattr(agent, "_llm_cover_letter", boom)
    draft = await agent.generate_application_draft(JOB, RESUME)
    assert draft["method"] == "template"
    assert "AI Engineer" in draft["cover_letter"]
    assert draft["tailored_resume"]["experience"] == RESUME["experience"]


async def test_generate_draft_uses_llm_when_available(monkeypatch):
    async def fake_llm(job, resume):
        return "Dear Team, hire me for AI Engineer. Sincerely, Divyam Garg"

    monkeypatch.setattr(agent, "_llm_cover_letter", fake_llm)
    draft = await agent.generate_application_draft(JOB, RESUME)
    assert draft["method"] == "llm"
    assert draft["cover_letter"].startswith("Dear Team")
