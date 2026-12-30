"""Spending guard. Every paid call reserves its estimate first, then settles the real cost.

Reservations happen inside a BEGIN IMMEDIATE transaction (`write_session`), so two requests
cannot both see room under the monthly cap.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from lucid_core.config import get_settings
from lucid_core.db import write_session
from lucid_core.errors import LucidError
from lucid_core.models import UsageLedger, UserSettings, now

ABANDONED_AFTER_SEC = 3600


@dataclass(frozen=True)
class Limits:
    """Micro-USD: ask first above `confirm`, never start one job above `per_job`."""

    confirm_micro_usd: int
    per_job_micro_usd: int
    monthly_micro_usd: int


def ceilings() -> Limits:
    """What the server's own settings allow. The starting point, and the most on a hosted server."""
    settings = get_settings()
    return Limits(
        settings.confirm_cost_threshold_micro_usd,
        settings.max_job_cost_micro_usd,
        settings.monthly_cost_cap_micro_usd,
    )


def limits(session: Session, user_id: str) -> Limits:
    server = asdict(ceilings())
    row = session.get(UserSettings, user_id)
    chosen = {**server, **((row.limits if row else None) or {})}
    if get_settings().hosted:
        chosen = {name: min(value, server[name]) for name, value in chosen.items()}
    return Limits(**chosen)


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
    _check(session, user_id, estimate, confirmed_max or 0)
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


def _check(session: Session, user_id: str, estimate: int, agreed: int) -> None:
    """Refuse spending past the cap, or a large `estimate` nobody agreed to."""
    allowed = limits(session, user_id)
    spent, cap = month_spend(session, user_id), allowed.monthly_micro_usd
    if estimate > allowed.per_job_micro_usd:
        raise LucidError(
            402,
            "over_job_cap",
            f"This could cost {usd(estimate)}, more than your {usd(allowed.per_job_micro_usd)} "
            "limit for one job. Pick a cheaper model, or raise the limit in Settings.",
            estimated_micro_usd=estimate,
            spent_micro_usd=spent,
            cap_micro_usd=allowed.per_job_micro_usd,
        )
    if estimate and spent + estimate > cap:
        raise LucidError(
            402,
            "over_cap",
            f"This would pass your {usd(cap)} monthly limit. You have {usd(max(0, cap - spent))} left.",
            estimated_micro_usd=estimate,
            spent_micro_usd=spent,
            cap_micro_usd=cap,
        )
    if estimate > allowed.confirm_micro_usd and estimate > agreed:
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


@contextmanager
def paid(
    user_id: str, endpoint: str, provider: str, estimate: int, confirmed_max: int | None = None
) -> Iterator[Meter]:
    """Reserve, run the block, then settle what it spent (or release if it spent nothing)."""
    with write_session() as session:
        ledger_id = reserve(
            session, user_id, endpoint, provider, estimate, confirmed_max=confirmed_max
        )
    meter = Meter()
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
