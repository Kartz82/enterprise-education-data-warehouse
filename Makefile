# Thin wrappers over docker compose and the Python CLIs (A-08).
PY ?= python3
AS_OF ?= 2026-06-01
export PYTHONPATH := python

.PHONY: help up down deploy redeploy generate api rebuild full incremental resume rerun backup freeze-check test test-unit test-integration smoke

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

api:             ## Serve the attendance API (Phase 3): make api AS_OF=2026-06-01
	$(PY) -m mock_api.serve --as-of $(AS_OF)

rebuild: up      ## Definition of done #1: redeploy, generate, full batch as of AS_OF, print the proof
	$(PY) -m orchestration.rebuild --as-of $(AS_OF)

full:            ## Full batch into an empty warehouse (needs `make api` running): make full AS_OF=2025-10-31
	$(PY) -m orchestration.run full --as-of $(AS_OF)

incremental:     ## Incremental batch (needs `make api AS_OF=...` running)
	$(PY) -m orchestration.run incremental --as-of $(AS_OF)

resume:          ## Continue the latest failed batch from its failed step
	$(PY) -m orchestration.run resume

rerun:           ## Reprocess a finished batch from raw: make rerun BATCH=3
	$(PY) -m orchestration.run rerun --batch-id $(BATCH)

backup:          ## Phase 8: datasets/backup/EduDW.bak + EduDW.bak.json (the proof the Windows restore is checked against)
	$(PY) -m utilities.backup create

freeze-check:    ## Phase 8: compare the deployed schema with sql/schema_freeze.json
	$(PY) -m utilities.schema

test-unit:       ## Tests that need no database
	$(PY) -m pytest -m "not integration and not mac"

test-integration: ## Tests against the running SQL Server
	$(PY) -m pytest -m "integration and not mac"

test: test-unit test-integration ## All tests except the Mac smoke test

smoke:           ## Mac only: Rosetta smoke test (Phase 1)
	$(PY) -m pytest -m mac -v
