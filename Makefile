.PHONY: up down reset health logs ps test lint format typecheck

PY := .venv/bin/python

up:            ## Create .env if missing, build and start everything
	@python3 scripts/init_env.py
	docker compose up --build -d --wait
	@$(MAKE) --no-print-directory health

down:          ## Stop containers, keep data
	docker compose down

reset:         ## Stop containers and delete the database volume
	docker compose down -v

health:        ## Show readiness and per-component health
	@curl -fsS http://127.0.0.1:8000/readyz && echo
	@curl -fsS http://127.0.0.1:8000/health && echo

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

test:
	cd backend && ../$(PY) -m pytest -q

lint:
	cd backend && ../$(PY) -m ruff check . && ../$(PY) -m ruff format --check .

format:
	cd backend && ../$(PY) -m ruff check --fix . && ../$(PY) -m ruff format .

typecheck:
	cd backend && ../$(PY) -m mypy app
