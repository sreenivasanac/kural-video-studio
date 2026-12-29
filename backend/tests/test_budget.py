import threading
import time

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import select

from lucid_core import budget
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import UsageLedger
from lucid_core.money import usd_to_micro_usd


@pytest.mark.parametrize(
    ("usd", "micro"),
    [("0.25", 250_000), ("15.00", 15_000_000), ("0.002153", 2_153), ("0.0000001", 1), ("0", 0)],
)
def test_usd_to_micro_usd_literals_round_up(usd, micro):
    assert usd_to_micro_usd(usd) == micro


@given(st.decimals(min_value=0, max_value=1000, places=9))
def test_rounding_never_undercharges_and_adds_less_than_one_unit(usd):
    micro = usd_to_micro_usd(usd)
    assert 0 <= micro - usd * 1_000_000 < 1


def reserve(user, micro, **kwargs):
    with write_session() as session:
        return budget.reserve(session, user.id, "ingest", "sarvam", micro, **kwargs)


def spend(user, usd):
    budget.settle(
        reserve(user, usd_to_micro_usd(usd), confirmed_max=usd_to_micro_usd(usd)),
        usd_to_micro_usd(usd),
    )


def test_24_cents_passes_and_26_cents_needs_confirmation(user):
    assert reserve(user, 240_000)
    with pytest.raises(LucidError) as error:
        reserve(user, 260_000)
    assert (error.value.status, error.value.code) == (409, "needs_confirmation")
    assert error.value.extra["estimated_micro_usd"] == 260_000
    assert reserve(user, 260_000, confirmed_max=260_000)


def test_confirming_a_lower_amount_does_not_cover_a_higher_estimate(user):
    with pytest.raises(LucidError) as error:
        reserve(user, 400_000, confirmed_max=300_000)
    assert error.value.code == "needs_confirmation"


def test_cap_counts_reserved_and_settled_and_ignores_released(user):
    spend(user, "10.00")
    held = reserve(user, 4_000_000, confirmed_max=4_000_000)
    with pytest.raises(LucidError) as error:
        reserve(user, 1_000_001, confirmed_max=2_000_000)
    assert (error.value.status, error.value.code) == (402, "over_cap")
    budget.release(held)
    assert reserve(user, 1_000_001, confirmed_max=2_000_000)


def test_two_requests_racing_at_14_90_only_let_one_through(user, monkeypatch):
    spend(user, "14.90")
    read_spend = budget.month_spend

    def slow_read(*args):
        """Hold the gap between reading the total and writing, so the requests truly overlap."""
        total = read_spend(*args)
        time.sleep(0.1)
        return total

    monkeypatch.setattr(budget, "month_spend", slow_read)
    barrier, results = threading.Barrier(2), []

    def attempt():
        barrier.wait()
        try:
            reserve(user, 80_000)
            results.append("ok")
        except LucidError as error:
            results.append(error.code)

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ok", "over_cap"]


def test_settle_is_final(user):
    ledger_id = reserve(user, 1_000)
    budget.settle(ledger_id, 700)
    budget.settle(ledger_id, 700)
    budget.release(ledger_id)
    with read_session() as session:
        row = session.scalar(select(UsageLedger))
        assert (row.status, row.actual_micro_usd) == ("settled", 700)
        assert budget.month_spend(session, user.id) == 700


def test_free_work_passes_even_at_the_cap(user):
    spend(user, "15.00")
    assert reserve(user, 0)


def test_abandoned_reservation_is_settled_at_its_estimate(user):
    """A crash mid-call may still have been billed, so an old reservation is counted, not freed."""
    reserve(user, 5_000)
    with write_session() as session:
        session.scalar(select(UsageLedger)).created_at -= 2 * 3600
    budget.settle_abandoned()
    with read_session() as session:
        assert budget.month_spend(session, user.id) == 5_000
        assert session.scalar(select(UsageLedger)).status == "settled"
