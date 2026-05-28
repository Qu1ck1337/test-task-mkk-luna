from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import OutboxMessage, Payment
from app.schemas import PaymentCreate


async def create_payment(
    session: AsyncSession,
    data: PaymentCreate,
    idempotency_key: str,
) -> Payment:
    try:
        async with session.begin():
            existing = await session.scalar(
                select(Payment).where(Payment.idempotency_key == idempotency_key)
            )
            if existing is not None:
                return existing

            payment = Payment(
                amount=data.amount,
                currency=data.currency,
                description=data.description,
                meta=data.metadata,
                idempotency_key=idempotency_key,
                webhook_url=str(data.webhook_url),
            )

            session.add(payment)
            await session.flush()
            session.add(
                OutboxMessage(
                    event_type="payment.created",
                    payload={"payment_id": str(payment.id)},
                )
            )
    except IntegrityError:
        await session.rollback()
        payment = await session.scalar(
            select(Payment).where(Payment.idempotency_key == idempotency_key)
        )
        if payment is None:
            raise

    return payment
