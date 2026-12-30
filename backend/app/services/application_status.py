"""Explicit application lifecycle state machine (Phase 5.3).

Legacy statuses (drafted/approved/applied/withdrawn) are preserved and the
extended pipeline adds discovered, shortlisted, needs_review, interview,
assessment, offer, rejected and archived.

Human-approval invariant: ``applied`` is reachable ONLY from ``approved``,
and ``approved`` itself is set only by an explicit user PATCH. Nothing in
any automated pipeline sets ``approved`` or ``applied``.
"""

from __future__ import annotations

ALLOWED_STATUSES: tuple[str, ...] = (
    "discovered",
    "shortlisted",
    "drafted",
    "needs_review",
    "approved",
    "applied",
    "interview",
    "assessment",
    "offer",
    "rejected",
    "withdrawn",
    "archived",
)
LEGACY_STATUSES: tuple[str, ...] = ("drafted", "approved", "applied", "withdrawn")

# Transition map: current status -> statuses a user may transition to.
# Same-state PATCH is always accepted as a no-op (no audit event).
TRANSITIONS: dict[str, set[str]] = {
    "discovered": {"shortlisted", "drafted", "withdrawn", "archived"},
    "shortlisted": {"drafted", "withdrawn", "archived"},
    "drafted": {"needs_review", "approved", "shortlisted", "withdrawn", "archived"},
    "needs_review": {"drafted", "approved", "withdrawn", "archived"},
    "approved": {"applied", "needs_review", "drafted", "withdrawn", "archived"},
    "applied": {"assessment", "interview", "offer", "rejected", "withdrawn", "archived"},
    "assessment": {"interview", "offer", "rejected", "withdrawn", "archived"},
    "interview": {"assessment", "offer", "rejected", "withdrawn", "archived"},
    "offer": {"withdrawn", "archived"},
    "rejected": {"archived"},
    "withdrawn": {"archived"},
    "archived": set(),
}

APPLIED_STATUSES = ("applied", "assessment", "interview", "offer")
TERMINAL_STATUSES = ("archived",)


class InvalidStatusError(ValueError):
    def __init__(self, status: str):
        self.status = status
        super().__init__(f"Invalid status. Allowed: {sorted(ALLOWED_STATUSES)}")


class InvalidTransitionError(ValueError):
    def __init__(self, current: str, target: str, reason: str | None = None):
        self.current = current
        self.target = target
        self.reason = reason
        allowed = allowed_next_statuses(current)
        message = f"Cannot transition from '{current}' to '{target}'."
        if reason:
            message += f" {reason}"
        message += f" Allowed next statuses: {allowed}"
        super().__init__(message)


def allowed_next_statuses(current: str) -> list[str]:
    """Statuses reachable from `current` (excluding same-state no-op)."""
    return sorted(TRANSITIONS.get(current, set()))


def validate_transition(current: str, target: str) -> bool:
    """Validate a requested status change.

    Returns True when a real transition should be recorded, False when the
    request is a same-state no-op. Raises InvalidStatusError for unknown
    statuses and InvalidTransitionError for disallowed transitions.
    """
    if target not in ALLOWED_STATUSES:
        raise InvalidStatusError(target)
    if target == current:
        return False
    if target == "applied":
        if current != "approved":
            raise InvalidTransitionError(
                current, target,
                "Applications can only be marked applied after explicit approval.",
            )
    allowed = TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidTransitionError(current, target)
    return True
