"""Dispatch pipeline: render, guard, claim, consume quota, send, log.

Ordering matters:

1. The template id is resolved from the environment; a scene without an id is
   a configuration failure and is logged without calling WeChat.
2. The payload is rendered through the registry and scanned by the content
   guard, so a payload carrying personal data or an amount never leaves the
   process and never reaches a log row.
3. The member openid is resolved. Without an openid the event is not claimed,
   so it can be retried after the binding is fixed.
4. A unique receipt row claims the dedupe key. A second delivery of the same
   event finds the receipt and stops there.
5. Quota is consumed atomically. No quota means no WeChat call and a
   skipped_no_quota log row.
6. The send is attempted with exponential backoff for busy error codes. 43101
   is never retried and clears the remaining quota for that template.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.services.clock import Clock, SystemClock
from app.services.content_guard import policies, scan_message
from app.services.members import MemberDirectoryPort, SqlMemberDirectory
from app.services.quota import QuotaPort, SqlQuotaStore
from app.services.wechat import SendResult, WechatClient, WechatTransportError
from app.templates.registry import TemplateError, TemplateRegistry

logger = logging.getLogger(__name__)

BUSY_ERRCODES: frozenset[int] = frozenset({-1, 45009, 45011})
QUOTA_EXHAUSTED_ERRCODE = 43101

SENT = "sent"
SKIPPED_NO_QUOTA = "skipped_no_quota"
FAILED = "failed"
DUPLICATE = "duplicate"


@dataclass(frozen=True, slots=True)
class DispatchJob:
    org_id: uuid.UUID
    member_id: uuid.UUID
    scene: str
    dedupe_key: str
    context: Mapping[str, Any]
    variant: str | None = None
    site_id: uuid.UUID | None = None
    event_id: str | None = None


@dataclass(frozen=True, slots=True)
class DispatchOutcome:
    scene: str
    status: str
    log_id: uuid.UUID | None = None
    errcode: int | None = None
    retry_count: int = 0
    reason: str | None = None

    @property
    def counted(self) -> bool:
        return self.status in (SENT, SKIPPED_NO_QUOTA, FAILED)


class DispatchService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        registry: TemplateRegistry | None = None,
        quota: QuotaPort | None = None,
        members: MemberDirectoryPort | None = None,
        wechat: WechatClient,
        clock: Clock | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        max_retries: int = 3,
        retry_base_delay_seconds: float = 0.5,
    ) -> None:
        self._sf = session_factory
        self._registry = registry or TemplateRegistry()
        self._quota = quota or SqlQuotaStore()
        self._members = members or SqlMemberDirectory()
        self._wechat = wechat
        self._clock = clock or SystemClock()
        self._sleep = sleeper
        self._max_retries = max_retries
        self._retry_base = retry_base_delay_seconds

    # -- public API -------------------------------------------------------

    def dispatch(self, job: DispatchJob) -> DispatchOutcome:
        template_id = self._registry.template_id(job.scene)
        if template_id is None:
            return self._log_only(
                job,
                result=FAILED,
                reason="template_not_configured",
                template_id=None,
                preview=None,
                digest=_empty_digest(),
            )

        try:
            message = self._registry.render(job.scene, job.context, job.variant)
        except TemplateError as exc:
            return self._log_only(
                job,
                result=FAILED,
                reason=f"template_error:{exc.code}"[:64],
                template_id=template_id,
                preview=None,
                digest=_empty_digest(),
            )

        violations = scan_message(message.data, message.page)
        if violations:
            return self._log_only(
                job,
                result=FAILED,
                reason=("content_policy:" + ",".join(policies(violations)))[:64],
                template_id=template_id,
                preview=None,
                digest=message.digest(),
            )

        with self._sf() as session:
            openid = self._members.openid_for(
                session, org_id=job.org_id, member_id=job.member_id
            )
        if not openid:
            return self._log_only(
                job,
                result=FAILED,
                reason="missing_openid",
                template_id=template_id,
                preview=_preview(message, template_id),
                digest=message.digest(),
            )

        receipt_id = self._claim(job)
        if receipt_id is None:
            return DispatchOutcome(scene=job.scene, status=DUPLICATE, reason="duplicate_event")

        with self._sf() as session:
            allowed = self._quota.consume(
                session,
                org_id=job.org_id,
                member_id=job.member_id,
                template_id=template_id,
            )
            session.commit()

        if not allowed:
            log_id = self._finalise(
                job,
                receipt_id=receipt_id,
                result=SKIPPED_NO_QUOTA,
                template_id=template_id,
                message=message,
                errcode=None,
                retry_count=0,
                reason="no_subscription_quota",
            )
            return DispatchOutcome(scene=job.scene, status=SKIPPED_NO_QUOTA, log_id=log_id)

        result, retry_count, transport_failed = self._send_with_retry(
            openid=openid,
            template_id=template_id,
            page=message.page,
            data=message.data,
        )

        if result.ok:
            log_id = self._finalise(
                job,
                receipt_id=receipt_id,
                result=SENT,
                template_id=template_id,
                message=message,
                errcode=0,
                retry_count=retry_count,
                reason=None,
            )
            return DispatchOutcome(
                scene=job.scene, status=SENT, log_id=log_id, errcode=0, retry_count=retry_count
            )

        if result.errcode == QUOTA_EXHAUSTED_ERRCODE:
            with self._sf() as session:
                self._quota.reset(
                    session,
                    org_id=job.org_id,
                    member_id=job.member_id,
                    template_id=template_id,
                )
                session.commit()
            reason = "user_refused_or_no_quota"
        elif transport_failed:
            reason = "transport_error"
        else:
            reason = "wechat_error"

        log_id = self._finalise(
            job,
            receipt_id=receipt_id,
            result=FAILED,
            template_id=template_id,
            message=message,
            errcode=result.errcode,
            retry_count=retry_count,
            reason=reason,
        )
        return DispatchOutcome(
            scene=job.scene,
            status=FAILED,
            log_id=log_id,
            errcode=result.errcode,
            retry_count=retry_count,
            reason=reason,
        )

    # -- internals --------------------------------------------------------

    def _claim(self, job: DispatchJob) -> uuid.UUID | None:
        with self._sf() as session:
            statement = (
                pg_insert(_receipt_table())
                .values(
                    org_id=job.org_id,
                    site_id=job.site_id,
                    dedupe_key=job.dedupe_key,
                    scene=job.scene,
                    event_id=job.event_id,
                    member_id=job.member_id,
                    status="dispatched",
                )
                .on_conflict_do_nothing(
                    index_elements=["org_id", "dedupe_key"],
                )
                .returning(_receipt_id_column())
            )
            receipt_id = session.execute(statement).scalar_one_or_none()
            session.commit()
            return receipt_id

    def _send_with_retry(
        self,
        *,
        openid: str,
        template_id: str,
        page: str,
        data: Mapping[str, str],
    ) -> tuple[SendResult, int, bool]:
        retries = 0
        while True:
            transport_failed = False
            try:
                result = self._wechat.send(
                    openid=openid,
                    template_id=template_id,
                    page=page,
                    data=data,
                )
            except WechatTransportError as exc:
                logger.warning("wechat transport error: %s", exc)
                result = SendResult(errcode=None, errmsg="transport_error")
                transport_failed = True

            if result.ok:
                return result, retries, False
            if result.errcode == QUOTA_EXHAUSTED_ERRCODE:
                return result, retries, transport_failed
            if (transport_failed or result.errcode in BUSY_ERRCODES) and retries < self._max_retries:
                delay = self._retry_base * (2**retries)
                self._sleep(delay)
                retries += 1
                continue
            return result, retries, transport_failed

    def _log_only(
        self,
        job: DispatchJob,
        *,
        result: str,
        reason: str,
        template_id: str | None,
        preview: str | None,
        digest: str,
    ) -> DispatchOutcome:
        with self._sf() as session:
            row = _send_log(job, result=result, template_id=template_id, preview=preview, digest=digest)
            row.errcode = None
            row.retry_count = 0
            row.failure_reason = reason
            session.add(row)
            session.commit()
            log_id = row.id
        return DispatchOutcome(scene=job.scene, status=result, log_id=log_id, reason=reason)

    def _finalise(
        self,
        job: DispatchJob,
        *,
        receipt_id: uuid.UUID,
        result: str,
        template_id: str,
        message: Any,
        errcode: int | None,
        retry_count: int,
        reason: str | None,
    ) -> uuid.UUID:
        with self._sf() as session:
            row = _send_log(
                job,
                result=result,
                template_id=template_id,
                preview=_preview(message, template_id),
                digest=message.digest(),
            )
            row.errcode = errcode
            row.retry_count = retry_count
            row.failure_reason = reason
            session.add(row)
            session.flush()
            session.execute(
                update(_receipt_table())
                .where(_receipt_id_column() == receipt_id)
                .values(
                    status=result,
                    send_log_id=row.id,
                    updated_at=datetime.now(timezone.utc),
                )
            )
            session.commit()
            return row.id


def _send_log(
    job: DispatchJob,
    *,
    result: str,
    template_id: str | None,
    preview: str | None,
    digest: str,
):
    from app.models import SubscribeSendLog

    return SubscribeSendLog(
        org_id=job.org_id,
        site_id=job.site_id,
        member_id=job.member_id,
        scene=job.scene,
        template_id=template_id,
        event_id=job.event_id,
        dedupe_key=job.dedupe_key,
        payload_digest=digest,
        payload_preview=preview,
        result=result,
    )


def _preview(message: Any, template_id: str) -> str:
    payload = {
        "template_id": template_id,
        "page": message.page,
        "data": dict(message.data),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)[:1000]


def _empty_digest() -> str:
    import hashlib

    return hashlib.sha256(b"").hexdigest()


def _receipt_table():
    from app.models import SubscribeEventReceipt

    return SubscribeEventReceipt


def _receipt_id_column():
    from app.models import SubscribeEventReceipt

    return SubscribeEventReceipt.id
