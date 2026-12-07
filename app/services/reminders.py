"""Ten minute scanner for event start reminders.

The scanner reads the read model (event_reminder_sources), looks for events
starting 24 hours and 2 hours ahead within the scan window, and dispatches the
event_reminder scene with the matching variant. The dedupe key contains the
event id, the member id and the window, so running the scan twice never sends
the same reminder twice.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import EventReminderSource
from app.services.clock import Clock, SystemClock
from app.services.dispatch import DispatchJob, DispatchOutcome, DispatchService

logger = logging.getLogger(__name__)

WINDOWS: tuple[tuple[str, int], ...] = (("24h", 24), ("2h", 2))


class ReminderScanner:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        dispatch: DispatchService,
        *,
        clock: Clock | None = None,
        interval_seconds: int = 600,
        grace_seconds: int = 300,
    ) -> None:
        self._sf = session_factory
        self._dispatch = dispatch
        self._clock = clock or SystemClock()
        self._interval = interval_seconds
        self._grace = grace_seconds

    def scan(self, now: datetime | None = None) -> list[DispatchOutcome]:
        moment = now or self._clock.now()
        outcomes: list[DispatchOutcome] = []
        for window, hours in WINDOWS:
            lower = moment + timedelta(hours=hours)
            upper = lower + timedelta(seconds=self._interval + self._grace)
            rows = self._rows(lower, upper)
            for row in rows:
                job = self._job(row, window)
                try:
                    outcomes.append(self._dispatch.dispatch(job))
                except Exception:  # one broken row must not stop the scan
                    logger.exception(
                        "reminder dispatch failed for event %s window %s", row.event_id, window
                    )
        return outcomes

    def _rows(self, lower: datetime, upper: datetime) -> Sequence[EventReminderSource]:
        with self._sf() as session:
            statement = (
                select(EventReminderSource)
                .where(
                    EventReminderSource.deleted_at.is_(None),
                    EventReminderSource.starts_at >= lower,
                    EventReminderSource.starts_at < upper,
                )
                .order_by(EventReminderSource.starts_at)
            )
            return list(session.execute(statement).scalars())

    def _job(self, row: EventReminderSource, window: str) -> DispatchJob:
        return DispatchJob(
            org_id=row.org_id,
            site_id=row.site_id,
            member_id=row.member_id,
            scene="event_reminder",
            variant=window,
            dedupe_key=f"event_reminder:{row.event_id}:{row.member_id}:{window}",
            event_id=row.event_id,
            context={
                "event_ref": row.event_id,
                "event_title": row.title,
                "starts_at": row.starts_at,
                "location": row.location or "详见活动详情",
            },
        )
