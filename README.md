# Async payments service

Небольшой сервис для асинхронной обработки платежей. API создает платеж, кладет событие в outbox, отдельный publisher отправляет событие в RabbitMQ, consumer эмулирует платежный шлюз и отправляет webhook.

## Стек

- FastAPI, Pydantic v2
- SQLAlchemy 2.0 async, PostgreSQL
- RabbitMQ, FastStream
- Alembic
- Docker Compose

## Запуск

```bash
docker compose up --build
```

API будет доступен на `http://localhost:8000`.

RabbitMQ management: `http://localhost:15673`, логин/пароль `guest/guest`.

## Примеры

Создать платеж:

```bash
curl -X POST http://localhost:8000/api/v1/payments \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: dev-key' \
  -H 'Idempotency-Key: order-1001' \
  -d '{
    "amount": "1500.00",
    "currency": "RUB",
    "description": "Оплата заказа 1001",
    "metadata": {"order_id": 1001},
    "webhook_url": "http://webhook:9000/webhook"
  }'
```

Ответ:

```json
{
  "payment_id": "7e35c2c5-bf90-4fd8-a8b8-4b7560a2fd46",
  "status": "pending",
  "created_at": "2026-05-26T10:00:00.000000Z"
}
```

Получить платеж:

```bash
curl http://localhost:8000/api/v1/payments/<payment_id_из_ответа_POST> \
  -H 'X-API-Key: dev-key'
```

Для локального запуска в compose есть сервис `webhook`, который принимает POST на
`http://webhook:9000/webhook` и пишет тело webhook в логи. Если поставить
`https://example.com/...`, платеж обработается, но webhook вернет `405 Method Not Allowed`,
после трех попыток сообщение уйдет в `payments.dlq`.

## Как это работает

1. `POST /api/v1/payments` проверяет `X-API-Key` и обязательный `Idempotency-Key`.
2. В одной транзакции создаются запись в `payments` и событие в `outbox`.
3. Фоновый publisher читает `outbox` через `FOR UPDATE SKIP LOCKED` и публикует сообщение в очередь `payments.new`.
4. Consumer получает сообщение, ждет 2-5 секунд, выставляет `succeeded` с вероятностью 90% или `failed` с вероятностью 10%.
5. После обработки consumer отправляет webhook. При ошибках сообщение переотправляется до 3 раз с экспоненциальной задержкой.
6. После третьей неудачной попытки сообщение уходит в `payments.dlq`.

## Миграции

В compose миграции применяются автоматически перед стартом API.

Локально:

```bash
alembic upgrade head
```

## Переменные окружения

```env
DATABASE_URL=postgresql+asyncpg://payments:payments@localhost:5433/payments
RABBIT_URL=amqp://guest:guest@localhost:5673/
API_KEY=dev-key
OUTBOX_POLL_INTERVAL=1
```
