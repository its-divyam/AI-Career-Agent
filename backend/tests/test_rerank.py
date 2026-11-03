"""Phase 4.1: LLM re-ranking — permutation validation, pure helpers, graph."""

import pytest

from app.agents.rerank_agent import (
    apply_rerank,
    deterministic_rank,
    rerank_jobs,
    validate_permutation,
)
from app.graph.match_runner import MatchState, rerank_node, score_node


def _scored(*ids: str) -> list[dict]:
    return [
        {
            "job_id": jid,
            "match_score": 90.0 - i * 10,
            "match_reasons": {"matched": ["Python"], "total_required": 2},
            "skill_gap": {"missing": ["Docker"]},
        }
        for i, jid in enumerate(ids)
    ]


class TestValidatePermutation:
    def test_valid_reordering_passes(self):
        assert validate_permutation(["a", "b", "c"], ["c", "a", "b"]) == ["c", "a", "b"]

    def test_identical_order_passes(self):
        assert validate_permutation(["a", "b"], ["a", "b"]) == ["a", "b"]

    def test_missing_id_rejected(self):
        assert validate_permutation(["a", "b", "c"], ["a", "b"]) is None

    def test_extra_id_rejected(self):
        assert validate_permutation(["a", "b"], ["a", "b", "c"]) is None

    def test_duplicate_id_rejected(self):
        assert validate_permutation(["a", "b"], ["a", "a"]) is None

    def test_non_list_rejected(self):
        assert validate_permutation(["a", "b"], "a, b") is None

    def test_non_string_members_rejected(self):
        # int members don't match the requested id set -> reject
        assert validate_permutation(["a", "b"], [1, 2]) is None


class TestPureHelpers:
    def test_apply_rerank_reorders_and_stamps_rank(self):
        out = apply_rerank(_scored("a", "b", "c"), ["c", "a", "b"])
        assert [s["job_id"] for s in out] == ["c", "a", "b"]
        assert [s["rank"] for s in out] == [1, 2, 3]
        # scores travel with their jobs
        assert out[0]["match_score"] == 70.0

    def test_apply_rerank_does_not_mutate_input(self):
        original = _scored("a", "b")
        snapshot = [dict(s) for s in original]
        apply_rerank(original, ["b", "a"])
        assert [s["job_id"] for s in original] == ["a", "b"]
        assert "rank" not in original[0]

    def test_deterministic_rank_stamps_score_order(self):
        out = deterministic_rank(_scored("a", "b"))
        assert [(s["job_id"], s["rank"]) for s in out] == [("a", 1), ("b", 2)]


class TestRerankJobs:
    @pytest.mark.asyncio
    async def test_returns_none_when_disabled(self, monkeypatch):
        from app.config import settings

        monkeypatch.setattr(settings, "LLM_RERANK_ENABLED", False)
        assert await rerank_jobs(["Python"], _scored("a", "b")) is None

    @pytest.mark.asyncio
    async def test_returns_none_for_single_candidate(self):
        # No LLM call needed for one job
        assert await rerank_jobs(["Python"], _scored("a")) is None

    @pytest.mark.asyncio
    async def test_falls_back_when_llm_down(self, monkeypatch):
        from app.config import settings

        monkeypatch.setattr(settings, "LLM_BASE_URL", "http://localhost:1")  # dead port
        assert await rerank_jobs(["Python"], _scored("a", "b")) is None

    @pytest.mark.asyncio
    async def test_llm_permutation_is_returned(self, monkeypatch):
        """Mocked Ollama: LLM reorders -> validated permutation comes back."""
        import httpx

        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"response": '["b", "a"]'}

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
        result = await rerank_jobs(["Python"], _scored("a", "b"))
        assert result == ["b", "a"]

    @pytest.mark.asyncio
    async def test_llm_garbage_rejected(self, monkeypatch):
        """LLM returns ids we didn't ask for -> fallback."""
        import httpx

        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"response": '["x", "y"]'}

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
        assert await rerank_jobs(["Python"], _scored("a", "b")) is None


class TestRerankNode:
    @pytest.mark.asyncio
    async def test_stamps_rank_in_score_order_when_llm_fails(self, monkeypatch):
        from app.config import settings

        monkeypatch.setattr(settings, "LLM_BASE_URL", "http://localhost:1")
        state: MatchState = {
            "resume_skills": ["Python"],
            "scored": _scored("a", "b", "c"),
            "jobs_meta": {},
        }
        out = await rerank_node(state)
        assert [(s["job_id"], s["rank"]) for s in out["scored"]] == [
            ("a", 1), ("b", 2), ("c", 3),
        ]

    @pytest.mark.asyncio
    async def test_tail_beyond_top_n_keeps_score_order(self, monkeypatch):
        """Only the head is re-ranked; the tail's ranks continue after it."""
        from app.config import settings

        monkeypatch.setattr(settings, "LLM_RERANK_TOP_N", 2)
        monkeypatch.setattr(settings, "LLM_BASE_URL", "http://localhost:1")
        state: MatchState = {
            "resume_skills": ["Python"],
            "scored": _scored("a", "b", "c", "d"),
            "jobs_meta": {},
        }
        out = await rerank_node(state)
        assert [s["job_id"] for s in out["scored"]] == ["a", "b", "c", "d"]
        assert [s["rank"] for s in out["scored"]] == [1, 2, 3, 4]

    @pytest.mark.asyncio
    async def test_llm_reorder_applied(self, monkeypatch):
        import httpx

        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"response": '["b", "a"]'}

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
        state: MatchState = {
            "resume_skills": ["Python"],
            "scored": _scored("a", "b"),
            "jobs_meta": {"a": {"title": "Dev"}, "b": {"title": "Eng"}},
        }
        out = await rerank_node(state)
        assert [s["job_id"] for s in out["scored"]] == ["b", "a"]
        assert out["scored"][0]["rank"] == 1


class TestScoreNodeStillPure:
    @pytest.mark.asyncio
    async def test_score_node_unchanged_contract(self):
        state: MatchState = {
            "resume_skills": ["python", "docker"],
            "jobs": [
                {"job_id": "j1", "requirements": ["Python", "SQL"]},
                {"job_id": "j2", "requirements": ["Python", "Docker"]},
            ],
        }
        out = await score_node(state)
        # j2 (2/2) must still outrank j1 (1/2) before rerank sees them
        assert [s["job_id"] for s in out["scored"]] == ["j2", "j1"]
