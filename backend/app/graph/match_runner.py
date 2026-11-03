from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.job_agent import score_match
from app.agents.rerank_agent import (
    apply_rerank,
    deterministic_rank,
    rerank_jobs,
)
from app.config import settings


class MatchState(TypedDict, total=False):
    """State for the job-matching graph. No DB access inside nodes."""

    user_id: str
    resume_id: str
    resume_skills: list[str]
    jobs: list[dict]  # each: {job_id, requirements: [...]}
    jobs_meta: dict  # job_id -> {title, company} (rerank context)
    scored: list[dict]  # each: {job_id, match_score, match_reasons, skill_gap, rank}
    top_n: int


async def score_node(state: MatchState) -> dict:
    scored = []
    for job in state.get("jobs", []):
        score, reasons, gap = score_match(
            state.get("resume_skills", []), job.get("requirements", [])
        )
        scored.append({
            "job_id": job["job_id"],
            "match_score": score,
            "match_reasons": reasons,
            "skill_gap": gap,
        })
    scored.sort(key=lambda m: m["match_score"], reverse=True)
    return {"scored": scored}


async def rerank_node(state: MatchState) -> dict:
    """Phase 4.1: LLM re-orders the top-N candidates (validated permutation);
    everything else keeps the deterministic score order. Always stamps `rank`."""
    scored = state.get("scored", [])
    top_n = settings.LLM_RERANK_TOP_N
    head, tail = scored[:top_n], scored[top_n:]

    ordered_ids = await rerank_jobs(
        state.get("resume_skills", []), head, state.get("jobs_meta", {})
    )
    if ordered_ids:
        head = apply_rerank(head, ordered_ids)
    else:
        head = deterministic_rank(head)
    # Tail keeps score order; ranks continue after the head.
    tail = [dict(s, rank=top_n + i) for i, s in enumerate(tail, start=1)]
    return {"scored": head + tail}


async def rank_node(state: MatchState) -> dict:
    top_n = state.get("top_n") or len(state.get("scored", []))
    return {"scored": state.get("scored", [])[:top_n]}


def build_match_graph():
    graph = StateGraph(MatchState)
    graph.add_node("score", score_node)
    graph.add_node("rerank", rerank_node)
    graph.add_node("rank", rank_node)
    graph.add_edge(START, "score")
    graph.add_edge("score", "rerank")
    graph.add_edge("rerank", "rank")
    graph.add_edge("rank", END)
    return graph.compile()


_match_graph = None


def get_match_graph():
    global _match_graph
    if _match_graph is None:
        _match_graph = build_match_graph()
    return _match_graph


async def run_matching(
    user_id: str,
    resume_id: str,
    resume_skills: list[str],
    jobs: list[dict],
    top_n: int = 20,
    graph=None,
    jobs_meta: dict | None = None,
) -> list[dict]:
    """Score + rerank + rank jobs. Returns the scored list (persistence is
    the route's job)."""
    compiled = graph or get_match_graph()
    final = await compiled.ainvoke({
        "user_id": user_id,
        "resume_id": resume_id,
        "resume_skills": resume_skills,
        "jobs": jobs,
        "jobs_meta": jobs_meta or {},
        "top_n": top_n,
    })
    return final.get("scored", [])
