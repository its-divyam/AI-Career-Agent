"""Phase 4.2: interview questions from skill gaps — agent + endpoint."""

from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
from app.agents.interview_agent import (
    generate_interview_questions,
    template_questions,
)
from app.database import Base, get_db
from app.main import app
from app.models.skill import SkillGapResult
from app.models.user import User
from app.utils.dependencies import get_current_user


class TestTemplateQuestions:
    def test_one_question_per_missing_skill_plus_behavioral(self):
        out = template_questions(["Docker", "Kubernetes"], "DevOps Engineer")
        assert out["method"] == "template"
        skill_qs = [q for q in out["questions"] if q["skill"]]
        behavioral = [q for q in out["questions"] if not q["skill"]]
        assert [q["skill"] for q in skill_qs] == ["Docker", "Kubernetes"]
        assert len(behavioral) == 2
        assert "Docker" in skill_qs[0]["question"]

    def test_every_question_nonempty(self):
        out = template_questions(["SQL"], "Data Scientist")
        assert all(q["question"].strip() for q in out["questions"])


class TestGenerateInterviewQuestions:
    async def test_falls_back_to_template_when_llm_down(self, monkeypatch):
        from app.config import settings

        monkeypatch.setattr(settings, "LLM_BASE_URL", "http://localhost:1")
        out = await generate_interview_questions(["Docker"], "Backend Engineer")
        assert out["method"] == "template"
        assert any(q["skill"] == "Docker" for q in out["questions"])

    async def test_llm_path_returns_validated_questions(self, monkeypatch):
        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "response": (
                        '[{"skill": "Docker", "question": "How do containers isolate '
                        'processes?"}, {"skill": null, "question": "Tell me about a '
                        'time you shipped under pressure."}]'
                    )
                }

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def post(self, *a, **k):
                return FakeResponse()

        monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
        out = await generate_interview_questions(["Docker"], "Backend Engineer")
        assert out["method"] == "llm"
        assert out["questions"][0]["skill"] == "Docker"
        assert out["questions"][1]["skill"] is None

    async def test_llm_skill_not_in_missing_mapped_to_none(self, monkeypatch):
        """LLM hallucinating a skill we don't have must not be trusted."""
        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "response": '[{"skill": "Quantum Computing", "question": "Explain superposition."}]'
                }

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def post(self, *a, **k):
                return FakeResponse()

        monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
        out = await generate_interview_questions(["Docker"], "Backend Engineer")
        assert out["questions"][0]["skill"] is None

    async def test_empty_missing_gives_behavioral_only(self, monkeypatch):
        from app.config import settings

        monkeypatch.setattr(settings, "LLM_BASE_URL", "http://localhost:1")
        out = await generate_interview_questions([], "Data Scientist")
        assert len(out["questions"]) == 2
        assert all(q["skill"] is None for q in out["questions"])


# --- Endpoint tests ---------------------------------------------------------


@pytest.fixture
async def api(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
        s.add(SkillGapResult(id="gap-1", user_id="user-a", resume_id="r-1",
                             target_role="DevOps Engineer",
                             have=["Python"], missing=["Docker", "Kubernetes"],
                             recommendations=[]))
        s.add(SkillGapResult(id="gap-b", user_id="user-b", resume_id="r-2",
                             target_role="Data Scientist",
                             have=[], missing=["Spark"], recommendations=[]))
        await s.commit()

    async def override_db():
        async with Session() as s:
            try:
                yield s
                await s.commit()
            except Exception:
                await s.rollback()
                raise

    current = {"id": "user-a"}
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=current["id"])

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test/api/v1") as client:
        yield client, current, Session

    app.dependency_overrides.clear()
    await engine.dispose()


async def test_questions_generated_and_persisted(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LLM_BASE_URL", "http://localhost:1")
    client, _, Session = api

    r = await client.post("/skill-gap/gap-1/interview-questions")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["method"] == "template"
    assert body["target_role"] == "DevOps Engineer"
    skill_qs = [q for q in body["questions"] if q["skill"]]
    assert {q["skill"] for q in skill_qs} == {"Docker", "Kubernetes"}

    # Persisted: list endpoint now returns the same questions.
    listed = (await client.get("/skill-gap")).json()
    row = next(g for g in listed if g["id"] == "gap-1")
    assert row["interview_questions"]["method"] == "template"


async def test_questions_ownership_isolated(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LLM_BASE_URL", "http://localhost:1")
    client, current, _ = api
    # user-a cannot generate for user-b's result
    r = await client.post("/skill-gap/gap-b/interview-questions")
    assert r.status_code == 404
    # switching identity works
    current["id"] = "user-b"
    r = await client.post("/skill-gap/gap-b/interview-questions")
    assert r.status_code == 200


async def test_questions_unknown_gap_404(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LLM_BASE_URL", "http://localhost:1")
    client, _, _ = api
    r = await client.post("/skill-gap/nope/interview-questions")
    assert r.status_code == 404
