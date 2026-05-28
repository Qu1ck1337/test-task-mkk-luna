from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.payments import router as payments_router
from app.services.outbox import OutboxPublisher


@asynccontextmanager
async def lifespan(app: FastAPI):
    publisher = OutboxPublisher()
    await publisher.start()
    app.state.outbox_publisher = publisher
    try:
        yield
    finally:
        await publisher.stop()


app = FastAPI(title="Payments service", lifespan=lifespan)
app.include_router(payments_router)
