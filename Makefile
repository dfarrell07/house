PY ?= .venv/bin/python

.PHONY: help install check test gate drift houses show refs list new

help: ## list the targets
	@awk -F':.*## ' 'BEGIN{n=split("seal unlock lock approve add-yubikey recovery-key agent-key",o," "); for(i=1;i<=n;i++) own[o[i]]=1} /^[a-z-]+:.*## /{printf "  %-12s %s%s\n", $$1, ($$1 in own ? "(owner) " : ""), $$2}' $(MAKEFILE_LIST)

install: ## create .venv from requirements-dev.txt and install the git hooks (needs Python 3.11 or newer)
	@python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || { echo "make install: Python 3.11 or newer is needed; python3 is $$(python3 --version 2>&1). Install a newer one (macOS: brew install python), open a new Terminal window, then run make install again."; exit 1; }
	python3 -m venv .venv
	.venv/bin/pip install --quiet --disable-pip-version-check --require-hashes -r requirements-dev.txt -r requirements-lint.txt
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

show: ## one element and what refers to it: make show ID=rm-kitchen [HOUSE=example]
	$(PY) -m tools.house show $(if $(HOUSE),--house $(HOUSE)) $(ID)

refs: ## what refers to an element: make refs ID=cir-07 [HOUSE=example]
	$(PY) -m tools.house refs $(if $(HOUSE),--house $(HOUSE)) $(ID)

list: ## elements, all or one kind: make list [KIND=rooms] [HOUSE=example]
	$(PY) -m tools.house list $(if $(HOUSE),--house $(HOUSE)) $(KIND)

new: ## stub element that fails check until filled in: make new KIND=rooms ID=rm-den [HOUSE=example]
	$(PY) -m tools.house new $(if $(HOUSE),--house $(HOUSE)) $(KIND) $(ID)

# Sealed bundles (docs/foundation.md, docs/keys-runbook.md): seal, unlock, lock, backup, approve, add-yubikey, recovery-key,
# verify-backup and agent-key come from the shared foundation.mk.
include foundation.mk
