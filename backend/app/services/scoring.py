"""Centralized weighted scoring service (resume-intelligence Phase 5/6).

Every score in the platform — resume quality, ATS compatibility — is a
weighted sum of normalized category scores computed here, so the formula
exists exactly once and is deterministic, explainable and configurable.

Score = Σ(category_weight × normalized_category_score)  →  0..100

Weights are validated: they must be positive and must sum (within
tolerance) to the configured total, otherwise the run is rejected instead
of silently producing an off-scale number.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

TOTAL_WEIGHT = 100.0
_SUM_TOLERANCE = 0.51  # allow float drift / minor rounding in env overrides


class InvalidWeightsError(ValueError):
    pass


@dataclass
class CategoryScore:
    """One scored category with the evidence behind its normalized score."""

    category: str
    label: str
    weight: float
    score: float  # normalized 0..1
    weighted: float  # score * weight
    details: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class WeightedResult:
    categories: list[CategoryScore]
    total: float
    weights_total: float
    algorithm: str
    issues: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total": round(self.total, 1),
            "weights_total": round(self.weights_total, 1),
            "algorithm": self.algorithm,
            "categories": [
                {
                    "category": c.category,
                    "label": c.label,
                    "weight": round(c.weight, 2),
                    "score": round(c.score, 4),
                    "weighted": round(c.weighted, 2),
                    "details": c.details,
                    "warnings": c.warnings,
                }
                for c in self.categories
            ],
        }


def parse_weights_from_env(raw: str, registry: dict[str, str], default: dict[str, float]) -> dict[str, float]:
    """Parse a JSON weights override, validating keys against the registry."""
    if not raw or not raw.strip():
        return dict(default)
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InvalidWeightsError(f"weights JSON invalid: {exc}") from exc
    if not isinstance(parsed, dict):
        raise InvalidWeightsError("weights JSON must be an object")
    unknown = set(parsed) - set(registry)
    if unknown:
        raise InvalidWeightsError(f"unknown weight categories: {sorted(unknown)}")
    merged = dict(default)
    for key, value in parsed.items():
        value = float(value)
        if value < 0 or value > TOTAL_WEIGHT:
            raise InvalidWeightsError(f"weight for '{key}' must be between 0 and {TOTAL_WEIGHT}")
        merged[key] = value
    return merged


def validate_weights(weights: dict[str, float]) -> float:
    total = sum(weights.values())
    if abs(total - TOTAL_WEIGHT) > _SUM_TOLERANCE:
        raise InvalidWeightsError(
            f"category weights must sum to {TOTAL_WEIGHT} (got {total:.2f})"
        )
    for key, value in weights.items():
        if value < 0:
            raise InvalidWeightsError(f"weight for '{key}' must be non-negative")
    return total


def weighted_total(
    *,
    scores: dict[str, float],
    weights: dict[str, float],
    labels: dict[str, str],
    details: dict[str, list[str]] | None = None,
    warnings: dict[str, list[str]] | None = None,
    algorithm: str,
    issues: list[dict] | None = None,
) -> WeightedResult:
    """Combine normalized category scores (0..1) with validated weights."""
    validate_weights(weights)
    categories: list[CategoryScore] = []
    total = 0.0
    for cat, weight in weights.items():
        raw = float(scores.get(cat, 0.0))
        normalized = max(0.0, min(1.0, raw))
        weighted = normalized * weight
        total += weighted
        categories.append(
            CategoryScore(
                category=cat,
                label=labels.get(cat, cat.replace("_", " ").title()),
                weight=weight,
                score=normalized,
                weighted=weighted,
                details=list((details or {}).get(cat, [])),
                warnings=list((warnings or {}).get(cat, [])),
            )
        )
    # Clamp to the scale: with validated weights this is already in range.
    total = max(0.0, min(TOTAL_WEIGHT, total))
    return WeightedResult(
        categories=categories, total=total, weights_total=sum(weights.values()),
        algorithm=algorithm, issues=list(issues or []),
    )
