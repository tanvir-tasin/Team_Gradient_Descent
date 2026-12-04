.PHONY: up down reset health logs ps test test-integration evaluate smoke replay reset-data demo-logins check-dashboards dashboards demo-intelligence-down demo-intelligence-up demo-db-down demo-db-up load-test validate security lint format typecheck load-invalid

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
	@echo "Operator UI: http://127.0.0.1:8080   (make demo-logins shows the passwords)"
	@echo "Grafana: http://127.0.0.1:3001 (admin / GRAFANA_ADMIN_PASSWORD in .env)   Prometheus: http://127.0.0.1:9090"

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

test:
	cd backend && ../$(PY) -m pytest -q

test-integration: ## Run all tests, including database tests, against a throwaway PostgreSQL
	@docker rm -f nrw-test-db >/dev/null 2>&1 || true
	@docker run -d --name nrw-test-db -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test \
		-e POSTGRES_DB=test -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql postgres:18-alpine >/dev/null
	@until docker exec nrw-test-db pg_isready -U test -d test >/dev/null 2>&1; do sleep 1; done; sleep 1
	cd backend && RUN_INTEGRATION=1 POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432 POSTGRES_USER=test \
		POSTGRES_PASSWORD=test POSTGRES_DB=test ../$(PY) -m pytest -q; \
		status=$$?; docker rm -f nrw-test-db >/dev/null; exit $$status

smoke:         ## Check a running stack end to end (baseline, B, C, B+C, invalid ingest, reset)
	@python3 scripts/smoke.py

replay:        ## Replay scenarios on a clean baseline, e.g. make replay S="b c"
	@docker compose exec -T api python -m app.cli replay $(S)

reset-data:    ## Restore the baseline data
	@docker compose exec -T api python -m app.cli reset

demo-logins:   ## Show the demo usernames and the Grafana login with their generated passwords
	@grep -E '^(COORDINATOR|CREW_LEAD|ANALYST|ADMIN)_PASSWORD=' .env | sed -E 's/^([A-Z_]+)_PASSWORD=(.*)/\L\1\E  \2/'
	@grep -E '^GRAFANA_ADMIN_PASSWORD=' .env | sed -E 's/^GRAFANA_ADMIN_PASSWORD=(.*)/grafana: admin  \1/'

check-dashboards: ## Run every Grafana panel query and report errors or empty panels
	@python3 scripts/check_dashboards.py

dashboards:    ## Regenerate the Grafana dashboards from monitoring/grafana/build_dashboards.py
	@python3 monitoring/grafana/build_dashboards.py

demo-intelligence-down: ## Resilience demo: stop the model service (queue switches to the fallback ranker)
	docker compose stop intelligence

demo-intelligence-up:   ## Bring the model service back (queue recovers by itself within about 15 s)
	docker compose start intelligence

demo-db-down:  ## Resilience demo: stop the database (queue stays up read-only, writes get 503)
	docker compose stop db

demo-db-up:    ## Bring the database back
	docker compose start db

load-test:     ## Load test at 10, 25 and 50 concurrent operators; writes docs/LOAD_TEST_REPORT.md
	@python3 scripts/load_test.py

validate:      ## Check patterns against the organizers' tags and the holdout file
	cd backend && ../$(PY) -m app.cli validate-offline --out ../docs/evaluation

security:      ## Dependency audit and static security check
	cd backend && ../$(PY) -m pip_audit -r requirements.txt && ../$(PY) -m bandit -q -r app -ll

load-invalid:  ## Run samples/invalid_ingest.csv through ingest to show rejection and logging
	@docker compose exec -T api python -m app.cli run-invalid

evaluate:      ## Re-run the ablation study and rewrite docs/evaluation/
	cd backend && ../$(PY) -m app.cli evaluate --out ../docs/evaluation

lint:
	cd backend && ../$(PY) -m ruff check . && ../$(PY) -m ruff format --check .

format:
	cd backend && ../$(PY) -m ruff check --fix . && ../$(PY) -m ruff format .

typecheck:
	cd backend && ../$(PY) -m mypy app
