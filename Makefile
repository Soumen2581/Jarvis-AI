.PHONY: infra up down api web worker test migrate

infra:
	docker compose up -d postgres redis

up:
	docker compose up --build

down:
	docker compose down

migrate:
	cd apps/api && . .venv/bin/activate && alembic upgrade head

api:
	cd apps/api && . .venv/bin/activate && uvicorn app.main:app --reload --port 8000

web:
	cd apps/web && npm run dev

worker:
	cd apps/api && . .venv/bin/activate && python -m app.workers.runner

test:
	cd apps/api && . .venv/bin/activate && \
	TEST_DATABASE_URL=postgresql+asyncpg://devos:devos@localhost:5432/devos_test \
	REDIS_URL=redis://localhost:6379/1 \
	API_CORS_ORIGINS=http://localhost:3000 \
	pytest -v
