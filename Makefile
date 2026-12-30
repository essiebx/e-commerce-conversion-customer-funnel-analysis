PYTHON ?= .venv/bin/python
STREAMLIT ?= .venv/bin/streamlit

.PHONY: setup test lint pipeline pipeline-backfill dashboard docker-up docker-pipeline

setup:
	python3 -m venv .venv
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -r requirements.txt
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest -v

test-cov:
	$(PYTHON) -m pytest --cov=pipeline --cov-report=term-missing --cov-fail-under=80

lint:
	$(PYTHON) -m ruff check pipeline analytics scripts tests
	$(PYTHON) -m mypy pipeline

pipeline:
	$(PYTHON) -m pipeline.orchestration.dag --mode incremental

pipeline-backfill:
	$(PYTHON) -m pipeline.orchestration.dag --mode backfill

dashboard:
	$(STREAMLIT) run app.py

docker-up:
	docker compose up --build dashboard

docker-pipeline:
	docker compose --profile batch run --rm pipeline
