import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from faststream import FastStream
from faststream.rabbit import RabbitBroker
from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Payment
from app.services.gateway import process_payment
from app.services.webhook import send_webhook_with_retry

logger = logging.getLogger(__name__)

broker = RabbitBroker(settings.rabbit_url)
app = FastStream(broker)


@broker.subscriber("payments.new")
async def handle_new_payment(message: dict) -> None:
    attempts = int(message.get("attempts", 0))

    try:
        payment_id = UUID(message["payment_id"])
        async with SessionLocal() as session:
            payment = await session.scalar(select(Payment).where(Payment.id == payment_id))
            if payment is None:
                raise RuntimeError(f"payment {payment_id} not found")

            if payment.status == "pending":
                payment.status = "succeeded" if await process_payment() else "failed"
                payment.processed_at = datetime.now(timezone.utc)
                await session.commit()

            await send_webhook_with_retry(payment)
    except Exception as exc:
        if attempts >= 2:
            await broker.publish(
                {**message, "error": str(exc), "failed_at": datetime.now(timezone.utc).isoformat()},
                queue="payments.dlq",
            )
            logger.exception("payment message moved to DLQ")
            return

        delay = 2**attempts
        await asyncio.sleep(delay)
        await broker.publish({**message, "attempts": attempts + 1}, queue="payments.new")
        logger.warning("payment message retry scheduled: attempt=%s error=%s", attempts + 1, exc)


@broker.subscriber("payments.dlq")
async def handle_dead_letter(message: dict) -> None:
    logger.error("dead letter message: %s", message)
