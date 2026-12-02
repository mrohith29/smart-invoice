"""Who may move an invoice where, and on what conditions.

The two-role split exists for one reason: **the person who edits the figures
must not be the person who approves them.** That is maker-checker, the standard
control in accounts payable, and it is why an admin here can approve, reject or
return an invoice but cannot edit a single field. An approver able to quietly
change the amount they are approving is not a control at all.

Consequences that follow from that principle rather than from convenience:

* A clerk corrects fields and submits; an admin decides. Neither does both.
* If an admin disagrees with a figure, they **return** the invoice to the clerk
  with a reason. They never fix it themselves.
* Whoever corrected a field, or submitted the invoice, is barred from
  approving it -- enforced here, not merely documented.
* Every transition is recorded with actor, role, time and reason, because a
  council must be able to answer "who approved this, and why" years later.

This module is pure: no HTTP, no database. The API layer translates a
`WorkflowError` into a status code.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from app.schemas.invoice import (
    InvoiceRecord,
    InvoiceStatus,
    Role,
    WorkflowAction,
    WorkflowEvent,
)


class WorkflowError(RuntimeError):
    """A refused transition, carrying the status code the API should return."""

    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class Actor:
    """Who is acting. Identity is asserted by the caller, not authenticated --
    see the README's known limits. The workflow is real; the login is not."""

    role: Role
    name: str


# action -> (roles allowed, statuses it may act from, resulting status)
_RULES: dict[WorkflowAction, tuple[tuple[Role, ...], tuple[InvoiceStatus, ...], InvoiceStatus]] = {
    "correct": (("clerk",), ("pending",), "pending"),
    "submit": (("clerk",), ("pending",), "awaiting_approval"),
    "approve": (("admin",), ("awaiting_approval",), "approved"),
    # Reject is open to both roles while approve is not, and that asymmetry is
    # deliberate: segregation of duties controls money *leaving*, and a
    # rejection moves none. A clerk can stop an invoice, never release one.
    # The practical case is a document that is not an invoice at all (fixture
    # 10, a bank-details change letter): routing that through the approver's
    # payment queue just to discard it dilutes the queue that is supposed to
    # hold payment decisions. Every rejection records who and why, so a
    # clerk's is as visible as an approver's. Noted in the README as a
    # considered departure from "approve or reject sits with the approver".
    "reject": (("clerk", "admin"), ("pending", "awaiting_approval"), "rejected"),
    "return": (("admin",), ("awaiting_approval",), "pending"),
}

# The UI calls the admin role "approver"; refusals should use the same word a
# clerk sees on screen rather than the internal role name.
_ROLE_WORDS: dict[Role, str] = {"clerk": "clerk", "admin": "approver"}

_STATUS_WORDS: dict[InvoiceStatus, str] = {
    "pending": "with the clerk for checking",
    "awaiting_approval": "waiting for an approver",
    "approved": "already approved",
    "rejected": "already rejected",
}

_ACTION_WORDS: dict[WorkflowAction, str] = {
    "correct": "edited",
    "submit": "submitted for approval",
    "approve": "approved",
    "reject": "rejected",
    "return": "returned to the clerk",
}


def target_status(action: WorkflowAction) -> InvoiceStatus:
    return _RULES[action][2]


def _correctors(record: InvoiceRecord) -> set[str]:
    return {c.by for c in record.corrections if c.by}


def check(
    record: InvoiceRecord,
    action: WorkflowAction,
    actor: Actor,
    *,
    reason: str | None = None,
) -> None:
    """Raise `WorkflowError` if this actor may not do this now."""
    roles, from_statuses, _ = _RULES[action]

    if actor.role not in roles:
        allowed = " or ".join(f"{_ROLE_WORDS[role]}s" for role in roles)
        raise WorkflowError(
            f"Only {allowed} can do that. Your role is "
            f"{_ROLE_WORDS[actor.role]}.",
            status_code=403,
        )

    if record.status not in from_statuses:
        raise WorkflowError(
            f"This invoice cannot be {_ACTION_WORDS[action]}: it is "
            f"{_STATUS_WORDS[record.status]}."
        )

    if action in ("reject", "return") and not (reason or "").strip():
        raise WorkflowError(
            f"A written reason is required to {action} an invoice, so the "
            "supplier and the clerk can be told why.",
            status_code=400,
        )

    blocked = record.validation.verdict == "blocked"

    if action == "submit" and blocked and not (reason or "").strip():
        raise WorkflowError(
            "This invoice is blocked. Fix the flagged fields, or write a note "
            "explaining why it should still go for approval."
        )

    if action == "approve":
        if blocked and not (reason or "").strip():
            raise WorkflowError(
                "This invoice is blocked. Approving it anyway requires a "
                "written reason, which is kept with the invoice."
            )
        # Maker-checker: the approver must be a second pair of eyes.
        if actor.name and actor.name in _correctors(record):
            raise WorkflowError(
                f"{actor.name} edited this invoice, so cannot also approve it. "
                "It needs a different approver."
            )
        if actor.name and actor.name == (record.submitted_by or ""):
            raise WorkflowError(
                f"{actor.name} submitted this invoice, so cannot also approve "
                "it. It needs a different approver."
            )


def apply(
    record: InvoiceRecord,
    action: WorkflowAction,
    actor: Actor,
    *,
    reason: str | None = None,
) -> WorkflowEvent:
    """Move the record and append the audit event. Call `check` first."""
    now = datetime.now(timezone.utc)
    previous = record.status
    record.status = target_status(action)

    if action == "submit":
        record.submitted_by = actor.name
        record.submitted_at = now
    elif action == "approve":
        record.approved_by = actor.name
        record.approved_at = now
        record.override_reason = (reason or "").strip() or None
    elif action == "return":
        # Back with the clerk: the earlier submission no longer stands.
        record.submitted_by = None
        record.submitted_at = None

    event = WorkflowEvent(
        action=action,
        role=actor.role,
        actor=actor.name,
        at=now,
        from_status=previous,
        to_status=record.status,
        reason=(reason or "").strip() or None,
    )
    record.events.append(event)
    return event
