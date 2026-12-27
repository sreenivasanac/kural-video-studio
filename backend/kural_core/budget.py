"""Microdollar BudgetGuard enforcing per-item, daily, monthly, and batch-queue caps."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from kural_core.contracts import (
    ComputeAndBudgetConfig,
    CostCategory,
    micros_to_usd,
    usd_to_micros,
)
from kural_core.models import BatchQueue, CostLedger


class BudgetExceededError(Exception):
    """Raised when an estimated spend would violate a configured budget cap."""

    def __init__(
        self,
        *,
        scope: Literal["per_item", "daily", "monthly", "queue"],
        requested_micros: int,
        limit_micros: int,
        spent_micros: int = 0,
    ) -> None:
        self.scope = scope
        self.requested_micros = requested_micros
        self.limit_micros = limit_micros
        self.spent_micros = spent_micros
        super().__init__(
            f"Budget cap exceeded ({scope}): requested ${micros_to_usd(requested_micros):.4f}, "
            f"already spent ${micros_to_usd(spent_micros):.4f}, "
            f"cap ${micros_to_usd(limit_micros):.4f}."
        )


@dataclass(slots=True)
class BudgetReservation:
    ledger_id: str
    estimated_cost_micros: int
    category: CostCategory
    provider: str


# Process-wide lock protecting shared daily/monthly ledger totals across concurrent queues on SQLite.
_SHARED_BUDGET_LOCK = asyncio.Lock()
_PG_BUDGET_ADVISORY_KEY = 72_819_403


class BudgetGuard:
    """Microdollar reservation & reconciliation guard backed by ``cost_ledger``."""

    async def get_spend_summary(
        self, session: AsyncSession, *, now: datetime | None = None
    ) -> dict[str, Any]:
        ts = now or datetime.now(UTC)
        day_start = ts.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = ts.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        daily_micros = int(
            await session.scalar(
                select(func.coalesce(func.sum(CostLedger.actual_cost_micros), 0)).where(
                    CostLedger.created_at >= day_start
                )
            )
            or 0
        )
        monthly_micros = int(
            await session.scalar(
                select(func.coalesce(func.sum(CostLedger.actual_cost_micros), 0)).where(
                    CostLedger.created_at >= month_start
                )
            )
            or 0
        )
        total_micros = int(
            await session.scalar(select(func.coalesce(func.sum(CostLedger.actual_cost_micros), 0)))
            or 0
        )

        cat_rows = (
            await session.execute(
                select(
                    CostLedger.category,
                    func.coalesce(func.sum(CostLedger.actual_cost_micros), 0),
                )
                .where(CostLedger.created_at >= month_start)
                .group_by(CostLedger.category)
            )
        ).all()
        by_category = {str(cat): int(val) for cat, val in cat_rows}

        prov_rows = (
            await session.execute(
                select(
                    CostLedger.provider,
                    func.coalesce(func.sum(CostLedger.actual_cost_micros), 0),
                )
                .where(CostLedger.created_at >= month_start)
                .group_by(CostLedger.provider)
            )
        ).all()
        by_provider = {str(prov): int(val) for prov, val in prov_rows}

        return {
            "daily_spent_micros": daily_micros,
            "daily_spent_usd": micros_to_usd(daily_micros),
            "monthly_spent_micros": monthly_micros,
            "monthly_spent_usd": micros_to_usd(monthly_micros),
            "total_spent_micros": total_micros,
            "total_spent_usd": micros_to_usd(total_micros),
            "by_category_micros": by_category,
            "by_provider_micros": by_provider,
        }

    async def check_and_reserve(
        self,
        session: AsyncSession,
        *,
        category: CostCategory,
        provider: str,
        units_estimated: float,
        unit_type: Literal["audio_sec", "tokens", "credits", "gpu_sec"],
        estimated_cost_micros: int,
        budget_config: ComputeAndBudgetConfig,
        video_id: str | None = None,
        batch_queue_id: str | None = None,
        max_item_cost_micros: int | None = None,
        max_queue_cost_micros: int | None = None,
        is_preview: bool = False,
        explicitly_confirmed: bool = False,
        now: datetime | None = None,
    ) -> BudgetReservation:
        """Verify per-item, daily, monthly, and optional queue caps, then reserve in ``cost_ledger``."""
        if estimated_cost_micros < 0:
            raise ValueError("estimated_cost_micros cannot be negative.")

        # 1. Per-item cap check
        item_limit = (
            max_item_cost_micros
            if max_item_cost_micros is not None
            else (None if explicitly_confirmed else usd_to_micros(budget_config.max_auto_spend_usd))
        )
        if item_limit is not None and estimated_cost_micros > item_limit:
            raise BudgetExceededError(
                scope="per_item",
                requested_micros=estimated_cost_micros,
                limit_micros=item_limit,
                spent_micros=0,
            )

        # Serialize shared daily/monthly cap check + reservation across all queues & workers.
        # Postgres uses a transaction-scoped advisory lock; SQLite pairs a process lock with WAL.
        async with _SHARED_BUDGET_LOCK:
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                await session.execute(text(f"SELECT pg_advisory_xact_lock({_PG_BUDGET_ADVISORY_KEY})"))

            # 2. Daily & monthly cap checks
            summary = await self.get_spend_summary(session, now=now)
            daily_cap = usd_to_micros(budget_config.daily_cap_usd)
            monthly_cap = usd_to_micros(budget_config.monthly_budget_usd)

            if summary["daily_spent_micros"] + estimated_cost_micros > daily_cap:
                raise BudgetExceededError(
                    scope="daily",
                    requested_micros=estimated_cost_micros,
                    limit_micros=daily_cap,
                    spent_micros=summary["daily_spent_micros"],
                )

            if summary["monthly_spent_micros"] + estimated_cost_micros > monthly_cap:
                raise BudgetExceededError(
                    scope="monthly",
                    requested_micros=estimated_cost_micros,
                    limit_micros=monthly_cap,
                    spent_micros=summary["monthly_spent_micros"],
                )

            # 3. Optional batch queue total cap check
            queue_obj: BatchQueue | None = None
            if batch_queue_id is not None:
                queue_obj = await session.get(BatchQueue, batch_queue_id)
                queue_limit = (
                    max_queue_cost_micros
                    if max_queue_cost_micros is not None
                    else (queue_obj.max_total_cost_micros if queue_obj is not None else None)
                )
                queue_spent = queue_obj.spent_cost_micros if queue_obj is not None else 0
                if queue_limit is not None and queue_spent + estimated_cost_micros > queue_limit:
                    raise BudgetExceededError(
                        scope="queue",
                        requested_micros=estimated_cost_micros,
                        limit_micros=queue_limit,
                        spent_micros=queue_spent,
                    )

            # Reserve immediately using actual_cost_micros = estimated_cost_micros until reconciled.
            entry = CostLedger(
                video_id=video_id,
                batch_queue_id=batch_queue_id,
                category=category,
                provider=provider,
                units_consumed=units_estimated,
                unit_type=unit_type,
                estimated_cost_micros=estimated_cost_micros,
                actual_cost_micros=estimated_cost_micros,
                is_preview=is_preview,
            )
            session.add(entry)
            if queue_obj is not None:
                queue_obj.spent_cost_micros += estimated_cost_micros
            await session.flush()

            return BudgetReservation(
                ledger_id=entry.id,
                estimated_cost_micros=estimated_cost_micros,
                category=category,
                provider=provider,
            )

    async def reconcile_actual(
        self,
        session: AsyncSession,
        ledger_id: str,
        *,
        actual_cost_micros: int,
        units_consumed: float | None = None,
    ) -> CostLedger:
        """Replace reserved estimate with final reconciled actual spend."""
        entry = await session.get(CostLedger, ledger_id)
        if entry is None:
            raise KeyError(f"CostLedger entry '{ledger_id}' not found.")
        delta = actual_cost_micros - entry.actual_cost_micros
        entry.actual_cost_micros = max(0, actual_cost_micros)
        if units_consumed is not None:
            entry.units_consumed = units_consumed
        if entry.batch_queue_id is not None:
            queue_obj = await session.get(BatchQueue, entry.batch_queue_id)
            if queue_obj is not None:
                queue_obj.spent_cost_micros = max(0, queue_obj.spent_cost_micros + delta)
        await session.flush()
        return entry

    async def release_reservation(self, session: AsyncSession, ledger_id: str) -> CostLedger:
        """Zero out a reservation when an upstream step fails before incurring billable cost."""
        return await self.reconcile_actual(session, ledger_id, actual_cost_micros=0, units_consumed=0.0)
