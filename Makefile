PYTHON := uv run python

.PHONY: setup seed ingest-live export-static build-static backend frontend test demo reset

setup:
	uv sync --python 3.12 --dev
	npm --prefix frontend install

seed:
	$(PYTHON) scripts/seed_demo_data.py

ingest-live:
	$(PYTHON) scripts/ingest_live_data.py --news-limit-per-ticker 2 --max-llm-articles 5 --llm-concurrency 3 --progress-every 10

export-static:
	$(PYTHON) scripts/export_public_dashboard_data.py

build-static: export-static
	npm --prefix frontend run build

backend:
	$(PYTHON) -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

frontend:
	npm --prefix frontend run dev -- --host 0.0.0.0 --port 5173

test:
	$(PYTHON) -m pytest
	npm --prefix frontend run typecheck

demo:
	docker compose up --build

reset:
	$(PYTHON) scripts/reset_demo.py
