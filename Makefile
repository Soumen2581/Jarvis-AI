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
	cd apps/api && . .venv/bin/activate && \
		unset API_CORS_ORIGINS API_PORT NEXT_PUBLIC_API_URL && \
		set -a && [ -f ../../.env ] && . ../../.env; set +a && \
		export API_CORS_ORIGINS=$${API_CORS_ORIGINS:-http://localhost:3100} && \
		export API_PORT=$${API_PORT:-8100} && \
		uvicorn app.main:app --host 0.0.0.0 --reload --port 8100

web:
	cd apps/web && \
		unset NEXT_PUBLIC_API_URL && \
		set -a && [ -f ../../.env ] && . ../../.env; set +a && \
		export NEXT_PUBLIC_API_URL=$${NEXT_PUBLIC_API_URL:-http://localhost:8100} && \
		npm run dev -- --hostname 0.0.0.0 --port 3100

worker:
	cd apps/api && . .venv/bin/activate && python -m app.workers.runner

test:
	cd apps/api && . .venv/bin/activate && \
	TEST_DATABASE_URL=postgresql+asyncpg://devos:devos@localhost:5432/devos_test \
	REDIS_URL=redis://localhost:6379/1 \
	API_CORS_ORIGINS=http://localhost:3100 \
	pytest -v
