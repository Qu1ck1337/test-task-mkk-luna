import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

import httpx

from app.models import Payment


def _json_safe(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def payment_webhook_payload(payment: Payment) -> dict:
    return {
        "payment_id": str(payment.id),
        "status": payment.status,
        "amount": _json_safe(payment.amount),
        "currency": payment.currency,
        "metadata": payment.meta,
        "processed_at": _json_safe(payment.processed_at),
        "sent_at": datetime.now(timezone.utc).isoformat(),
    }


async def send_webhook_with_retry(payment: Payment) -> None:
    payload = payment_webhook_payload(payment)
    last_error: Exception | None = None

    async with httpx.AsyncClient(timeout=5) as client:
        for attempt in range(3):
            try:
                response = await client.post(payment.webhook_url, json=payload)
                response.raise_for_status()
                return
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < 2:
                    await asyncio.sleep(2**attempt)

    raise RuntimeError(f"webhook failed: {last_error}")
