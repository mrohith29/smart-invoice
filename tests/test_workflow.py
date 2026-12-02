"""The transition rules, tested directly rather than through HTTP.

The API tests walk representative journeys; this walks the whole matrix, so a
rule accidentally widened shows up here.
"""

from __future__ import annotations

import pytest

from app.domains.workflow.transitions import (
    Actor,
    WorkflowError,
    apply,
    check,
    target_status,
)
from tests.factories import make_record

STATUSES = ("pending", "awaiting_approval", "approved", "rejected")
CLERK = Actor(role="clerk", name="Sam Clerk")
ADMIN = Actor(role="admin", name="Dana Approver")

# (action, role) -> the statuses it may be performed from
ALLOWED_FROM = {
    ("correct", "clerk"): {"pending"},
    ("correct", "admin"): set(),
    ("submit", "clerk"): {"pending"},
    ("submit", "admin"): set(),
    ("approve", "clerk"): set(),
    ("approve", "admin"): {"awaiting_approval"},
    ("reject", "clerk"): {"pending", "awaiting_approval"},
    ("reject", "admin"): {"pending", "awaiting_approval"},
    ("return", "clerk"): set(),
    ("return", "admin"): {"awaiting_approval"},
}


@pytest.mark.parametrize(
    "action,expected",
    [
        ("correct", "pending"),
        ("submit", "awaiting_approval"),
        ("approve", "approved"),
        ("reject", "rejected"),
        ("return", "pending"),
    ],
)
def test_each_action_has_a_defined_destination(action, expected):
    assert target_status(action) == expected


@pytest.mark.parametrize("key", sorted(ALLOWED_FROM))
def test_the_permission_matrix_is_exactly_as_intended(key):
    action, role = key
    actor = CLERK if role == "clerk" else ADMIN

    for status in STATUSES:
        record = make_record(status=status)
        # reject and return always need a reason; supply one so this test is
        # only measuring role and status, not the reason rule.
        reason = "a stated reason"
        try:
            check(record, action, actor, reason=reason)
            permitted = True
        except WorkflowError:
            permitted = False

        assert permitted is (status in ALLOWED_FROM[key]), (
            f"{role} performing {action} from {status}: "
            f"expected {'allowed' if status in ALLOWED_FROM[key] else 'refused'}"
        )


def test_terminal_states_admit_nothing():
    for status in ("approved", "rejected"):
        record = make_record(status=status)
        for actor in (CLERK, ADMIN):
            for action in ("correct", "submit", "approve", "reject", "return"):
                with pytest.raises(WorkflowError):
                    check(record, action, actor, reason="a stated reason")


def test_a_refused_role_reports_403_and_a_refused_state_reports_409():
    record = make_record(status="awaiting_approval")

    with pytest.raises(WorkflowError) as wrong_role:
        check(record, "approve", CLERK)
    assert wrong_role.value.status_code == 403

    with pytest.raises(WorkflowError) as wrong_state:
        check(make_record(status="pending"), "approve", ADMIN)
    assert wrong_state.value.status_code == 409


def test_applying_a_transition_records_the_audit_event():
    record = make_record(status="awaiting_approval")
    event = apply(record, "approve", ADMIN, reason="Checked against the PO.")

    assert record.status == "approved"
    assert record.approved_by == "Dana Approver"
    assert event.from_status == "awaiting_approval"
    assert event.to_status == "approved"
    assert event.actor == "Dana Approver"
    assert event.reason == "Checked against the PO."
    assert record.events == [event]


def test_returning_clears_the_previous_submission():
    record = make_record(status="awaiting_approval")
    apply(record, "submit", CLERK)  # sets submitted_by
    record.status = "awaiting_approval"

    apply(record, "return", ADMIN, reason="Wrong cost centre.")
    assert record.status == "pending"
    assert record.submitted_by is None
    assert record.submitted_at is None


def test_a_blank_reason_does_not_count_as_a_reason():
    record = make_record(status="awaiting_approval")
    with pytest.raises(WorkflowError) as caught:
        check(record, "return", ADMIN, reason="   \n ")
    assert caught.value.status_code == 400
