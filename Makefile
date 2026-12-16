PY ?= .venv/bin/python

.PHONY: help install check test gate drift houses

help: ## list the targets
	@awk -F':.*## ' '/^[a-z-]+:.*## /{printf "  %-12s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## create .venv from requirements-dev.txt and install the git hooks
	python3 -m venv .venv
	.venv/bin/pip install --quiet --disable-pip-version-check --require-hashes -r requirements-dev.txt
	git config core.hooksPath .githooks

check: ## policy, spec and sealed-bundle validation (what the pre-commit hook and CI run)
	$(PY) -m tools.house check

test: ## unit tests
	$(PY) -m unittest discover -s tests

drift: ## shared files still match foundation.manifest
	sh .githooks/manifest check

gate: drift check test ## everything a commit must pass

houses: ## list the houses
	$(PY) -m tools.house houses

# Sealed bundles (docs/foundation.md, docs/keys-runbook.md): seal, unlock, lock, backup, approve, add-yubikey, recovery-key,
# verify-backup and agent-key come from the shared foundation.mk.
include foundation.mk
