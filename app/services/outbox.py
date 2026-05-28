import asyncio
import logging
from contextlib import suppress
from datetime import datetime, timedelta, timezone

from faststream.rabbit import RabbitBroker
from sqlalchemy import or_, select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import OutboxMessage

logger = logging.getLogger(__name__)


class OutboxPublisher:
    def __init__(self) -> None:
        self._broker = RabbitBroker(settings.rabbit_url)
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    async def start(self) -> None:
        await self._broker.connect()
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._stopping.set()
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        await self._broker.close()

    async def _run(self) -> None:
        while not self._stopping.is_set():
            try:
                await self._publish_batch()
            except Exception:
                logger.exception("outbox publisher iteration failed")
            await asyncio.sleep(settings.outbox_poll_interval)

    async def _publish_batch(self, limit: int = 50) -> None:
        now = datetime.now(timezone.utc)
        async with SessionLocal() as session:
            async with session.begin():
                query = (
                    select(OutboxMessage)
                    .where(
                        OutboxMessage.status == "pending",
                        or_(
                            OutboxMessage.next_attempt_at.is_(None),
                            OutboxMessage.next_attempt_at <= now,
                        ),
                    )
                    .order_by(OutboxMessage.id)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
                messages = list((await session.scalars(query)).all())

                for message in messages:
                    try:
                        await self._broker.publish(
                            message.payload,
                            queue="payments.new",
                            headers={"x-outbox-id": str(message.id)},
                        )
                        message.status = "published"
                        message.published_at = now
                    except Exception as exc:
                        message.attempts += 1
                        message.last_error = str(exc)
                        message.next_attempt_at = now + timedelta(seconds=2**message.attempts)
                        if message.attempts >= 3:
                            message.status = "failed"
