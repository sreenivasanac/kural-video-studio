"""Tests for microdollar BudgetGuard reservation, cap enforcement, and reconciliation."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from kural_core.budget import BudgetExceededError, BudgetGuard
from kural_core.contracts import ComputeAndBudgetConfig
from kural_core.models import BatchQueue


@pytest.mark.asyncio
async def test_budget_guard_reserve_reconcile_and_caps(db_session: AsyncSession) -> None:
    guard = BudgetGuard()
    cfg = ComputeAndBudgetConfig(
        max_auto_spend_usd=0.50,
        daily_cap_usd=1.00,
        monthly_budget_usd=2.00,
    )

    # 1. Per-item cap rejects single item > $0.50
    with pytest.raises(BudgetExceededError) as exc_item:
        await guard.check_and_reserve(
            db_session,
            category="asr",
            provider="sarvam:saaras:v4",
            units_estimated=7200,
            unit_type="audio_sec",
            estimated_cost_micros=600_000,
            budget_config=cfg,
        )
    assert exc_item.value.scope == "per_item"

    # 2. Valid reservation ($0.40) succeeds and updates summary immediately
    res1 = await guard.check_and_reserve(
        db_session,
        category="asr",
        provider="sarvam:saaras:v4",
        units_estimated=3600,
        unit_type="audio_sec",
        estimated_cost_micros=400_000,
        budget_config=cfg,
    )
    await db_session.commit()
    summary = await guard.get_spend_summary(db_session)
    assert summary["daily_spent_micros"] == 400_000

    # 3. Reconcile actual spend down to $0.31
    await guard.reconcile_actual(db_session, res1.ledger_id, actual_cost_micros=310_000)
    await db_session.commit()
    summary = await guard.get_spend_summary(db_session)
    assert summary["daily_spent_micros"] == 310_000

    # 4. Daily cap rejects when daily_spent + request > $1.00
    await guard.check_and_reserve(
        db_session,
        category="llm",
        provider="gemini_byok",
        units_estimated=50000,
        unit_type="tokens",
        estimated_cost_micros=500_000,
        budget_config=cfg,
    )
    await db_session.commit()
    with pytest.raises(BudgetExceededError) as exc_daily:
        await guard.check_and_reserve(
            db_session,
            category="asr",
            provider="sarvam:saaras:v4",
            units_estimated=1800,
            unit_type="audio_sec",
            estimated_cost_micros=250_000,
            budget_config=cfg,
        )
    assert exc_daily.value.scope == "daily"


@pytest.mark.asyncio
async def test_budget_guard_queue_cap_and_release(db_session: AsyncSession) -> None:
    guard = BudgetGuard()
    cfg = ComputeAndBudgetConfig(max_auto_spend_usd=2.0, daily_cap_usd=10.0, monthly_budget_usd=20.0)

    queue = BatchQueue(
        name="Vedanta Playlist",
        source_type="playlist",
        pipeline_stages_json=["ingest", "asr", "summary"],
        status="running",
        max_item_cost_micros=500_000,
        max_total_cost_micros=600_000,
    )
    db_session.add(queue)
    await db_session.commit()

    res = await guard.check_and_reserve(
        db_session,
        category="asr",
        provider="sarvam:saaras:v4",
        units_estimated=3600,
        unit_type="audio_sec",
        estimated_cost_micros=350_000,
        budget_config=cfg,
        batch_queue_id=queue.id,
        max_item_cost_micros=queue.max_item_cost_micros,
    )
    await db_session.commit()
    await db_session.refresh(queue)
    assert queue.spent_cost_micros == 350_000

    # Second $350k would exceed $600k queue total cap
    with pytest.raises(BudgetExceededError) as exc_q:
        await guard.check_and_reserve(
            db_session,
            category="asr",
            provider="sarvam:saaras:v4",
            units_estimated=3600,
            unit_type="audio_sec",
            estimated_cost_micros=350_000,
            budget_config=cfg,
            batch_queue_id=queue.id,
            max_item_cost_micros=queue.max_item_cost_micros,
        )
    assert exc_q.value.scope == "queue"

    # Releasing the first reservation restores queue headroom
    await guard.release_reservation(db_session, res.ledger_id)
    await db_session.commit()
    await db_session.refresh(queue)
    assert queue.spent_cost_micros == 0
