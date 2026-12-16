import uuid
from collections.abc import Callable

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import PipelineRun, User, UserRole


@pytest.fixture
def admin(make_user: Callable[..., User]) -> User:
    return make_user(email="admin@amalitech.com", role=UserRole.ADMIN)


def start_run(db: Session, admin: User, status: str | None = None) -> PipelineRun:
    run = PipelineRun(triggered_by=admin.id)
    if status is not None:
        run.status = status
    db.add(run)
    db.commit()
    return run


def test_new_run_starts_running_with_a_uuid(db: Session, admin: User) -> None:
    run = start_run(db, admin)

    assert isinstance(run.run_id, uuid.UUID)
    assert run.status == "running"
    assert run.started_at is not None
    assert run.finished_at is None
    assert run.error_message is None


def test_raw_row_counts_start_empty(db: Session, admin: User) -> None:
    run = start_run(db, admin)

    counts = (run.pos_sales_rows, run.online_orders_rows, run.feedback_rows, run.inventory_rows)
    assert counts == (None, None, None, None)


def test_unknown_status_is_rejected(db: Session, admin: User) -> None:
    with pytest.raises(IntegrityError):
        start_run(db, admin, status="done")


@pytest.mark.parametrize("active", ["running", "ingested", "validated", "loaded"])
def test_only_one_active_run_at_a_time(db: Session, admin: User, active: str) -> None:
    start_run(db, admin, status=active)

    with pytest.raises(IntegrityError):
        start_run(db, admin)


@pytest.mark.parametrize("finished", ["reconciled", "failed"])
def test_new_run_allowed_after_previous_one_finished(
    db: Session, admin: User, finished: str
) -> None:
    start_run(db, admin, status=finished)
    start_run(db, admin, status="failed")

    assert start_run(db, admin).status == "running"
