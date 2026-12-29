"""Spending guard. Every paid call reserves its estimate first, then settles the real cost.

Reservations happen inside a BEGIN IMMEDIATE transaction (`write_session`), so two requests
cannot both see room under the monthly cap.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from lucid_core.config import get_settings
from lucid_core.db import write_session
from lucid_core.errors import LucidError
from lucid_core.models import UsageLedger, now

ABANDONED_AFTER_SEC = 3600


def month_key() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def month_spend(session: Session, user_id: str) -> int:
    """This month's settled spend plus what is currently reserved."""
    amount = case(
        (UsageLedger.status == "settled", UsageLedger.actual_micro_usd),
        (UsageLedger.status == "reserved", UsageLedger.estimated_micro_usd),
        else_=0,
    )
    query = select(func.coalesce(func.sum(amount), 0)).where(
        UsageLedger.user_id == user_id, UsageLedger.month_ym == month_key()
    )
    return int(session.scalar(query) or 0)


def usd(micro: int) -> str:
    return f"${micro / 1_000_000:.2f}"


def reserve(
    session: Session,
    user_id: str,
    endpoint: str,
    provider: str,
    estimate: int,
    *,
    confirmed_max: int | None = None,
    job_id: str | None = None,
) -> str:
    """Hold `estimate` against the monthly cap. `session` must come from `write_session`."""
    _check(session, user_id, estimate, estimate, confirmed_max or 0)
    row = UsageLedger(
        user_id=user_id,
        job_id=job_id,
        endpoint=endpoint,
        provider=provider,
        estimated_micro_usd=estimate,
        month_ym=month_key(),
    )
    session.add(row)
    session.flush()
    return row.id


def _check(session: Session, user_id: str, new: int, estimate: int, agreed: int) -> None:
    """Refuse `new` spending past the cap, or a step whose whole `estimate` nobody agreed to."""
    settings = get_settings()
    spent, cap = month_spend(session, user_id), settings.monthly_cost_cap_micro_usd
    if new and spent + new > cap:
        raise LucidError(
            402,
            "over_cap",
            f"This would pass your {usd(cap)} monthly limit. You have {usd(max(0, cap - spent))} left.",
            estimated_micro_usd=estimate,
            spent_micro_usd=spent,
            cap_micro_usd=cap,
        )
    if estimate > settings.confirm_cost_threshold_micro_usd and estimate > agreed:
        raise LucidError(
            409,
            "needs_confirmation",
            f"This will cost about {usd(estimate)}.",
            estimated_micro_usd=estimate,
            spent_micro_usd=spent,
            cap_micro_usd=cap,
        )


def _finish(ledger_id: str, **values: object) -> None:
    with write_session() as session:
        session.execute(
            update(UsageLedger)
            .where(UsageLedger.id == ledger_id, UsageLedger.status == "reserved")
            .values(**values)
        )


def settle(ledger_id: str, actual: int) -> None:
    _finish(ledger_id, status="settled", actual_micro_usd=actual)


def release(ledger_id: str) -> None:
    _finish(ledger_id, status="released")


@dataclass
class Meter:
    """Adds up what the calls inside one reservation really cost."""

    spent: int = 0

    def add(self, micro: int) -> None:
        self.spent += micro

    def hold(self, micro: int) -> None:
        """Ask before a call the first estimate didn't include. Only `paid` has a limit to check."""


@dataclass
class _Reservation(Meter):
    user_id: str = ""
    ledger_id: str = ""
    agreed: int = 0

    def hold(self, micro: int) -> None:
        with write_session() as session:
            row = session.get_one(UsageLedger, self.ledger_id)
            _check(session, self.user_id, micro, row.estimated_micro_usd + micro, self.agreed)
            row.estimated_micro_usd += micro


@contextmanager
def paid(
    user_id: str, endpoint: str, provider: str, estimate: int, confirmed_max: int | None = None
) -> Iterator[Meter]:
    """Reserve, run the block, then settle what it spent (or release if it spent nothing)."""
    with write_session() as session:
        ledger_id = reserve(
            session, user_id, endpoint, provider, estimate, confirmed_max=confirmed_max
        )
    meter = _Reservation(user_id=user_id, ledger_id=ledger_id, agreed=confirmed_max or 0)
    try:
        yield meter
    finally:
        if meter.spent:
            settle(ledger_id, meter.spent)
        else:
            release(ledger_id)


def settle_abandoned() -> None:
    """Count request reservations left open by a crash; the provider may have billed them."""
    with write_session() as session:
        session.execute(
            update(UsageLedger)
            .where(
                UsageLedger.status == "reserved",
                UsageLedger.job_id.is_(None),
                UsageLedger.created_at < now() - ABANDONED_AFTER_SEC,
            )
            .values(status="settled", actual_micro_usd=UsageLedger.estimated_micro_usd)
        )
