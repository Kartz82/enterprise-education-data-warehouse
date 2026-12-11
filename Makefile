# Thin wrappers over docker compose and the Python CLIs (A-08).
# `make rebuild` (Definition of done #1) is completed in Phase 7, once every step exists.
PY ?= python3
export PYTHONPATH := python

.PHONY: help up down deploy redeploy generate test test-unit test-integration smoke

help:            ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/ —/'

up:              ## Start SQL Server and wait until it is healthy
	docker compose up -d --wait sqlserver

down:            ## Stop SQL Server (data volume is kept)
	docker compose down

deploy:          ## Create or update the database, schemas, login, tables and procs
	$(PY) -m utilities.deploy

redeploy:        ## Drop EduDW and deploy from scratch
	$(PY) -m utilities.deploy --drop

generate:        ## Generate the synthetic sources and the defect manifest (Phase 2)
	$(PY) -m generator.generate

test-unit:       ## Tests that need no database
	$(PY) -m pytest -m "not integration and not mac"

test-integration: ## Tests against the running SQL Server
	$(PY) -m pytest -m "integration and not mac"

test: test-unit test-integration ## All tests except the Mac smoke test

smoke:           ## Mac only: Rosetta smoke test (Phase 1)
	$(PY) -m pytest -m mac -v
