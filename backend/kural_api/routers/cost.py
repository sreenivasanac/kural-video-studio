"""Cost ledger summary & entries router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import get_db_session, require_scope
from kural_api.schemas import CostLedgerEntryResponse, CostSummaryResponse
from kural_core.budget import BudgetGuard
from kural_core.models import CostLedger, User

router = APIRouter(prefix="/api/cost", tags=["cost"])
_budget_guard = BudgetGuard()


@router.get("/summary", response_model=CostSummaryResponse)
async def get_cost_summary(
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> CostSummaryResponse:
    summary = await _budget_guard.get_spend_summary(session)
    return CostSummaryResponse(**summary)


@router.get("/ledger", response_model=list[CostLedgerEntryResponse])
async def list_cost_ledger(
    limit: int = Query(100, ge=1, le=500),
    category: str | None = Query(default=None),
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[CostLedgerEntryResponse]:
    stmt = select(CostLedger).order_by(CostLedger.created_at.desc()).limit(limit)
    if category:
        stmt = stmt.where(CostLedger.category == category)
    rows = list((await session.scalars(stmt)).all())
    return [
        CostLedgerEntryResponse(
            id=r.id,
            video_id=r.video_id,
            batch_queue_id=r.batch_queue_id,
            category=r.category,
            provider=r.provider,
            units_consumed=r.units_consumed,
            unit_type=r.unit_type,
            estimated_cost_micros=r.estimated_cost_micros,
            actual_cost_micros=r.actual_cost_micros,
            is_preview=r.is_preview,
            created_at=r.created_at,
        )
        for r in rows
    ]
