PY ?= .venv/bin/python

.PHONY: help install check test houses show refs list new new-house export plan dxf gltf ifc quantities state-diff words-init words-check trust-check approve-trust codeowners

help: ## list the targets
	@awk -F':.*## ' 'BEGIN{n=split("seal unlock lock approve add-yubikey recovery-key agent-key approve-trust",o," "); for(i=1;i<=n;i++) own[o[i]]=1} /^[a-z-]+:.*## /{printf "  %-12s %s%s\n", $$1, ($$1 in own ? "(owner) " : ""), $$2}' $(MAKEFILE_LIST)

PYTHON ?= python3

install: ## create .venv from the pinned requirements and install the git hooks (needs Python 3.12 or newer)
	@$(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 12))' || { echo "install: $(PYTHON) is older than Python 3.12: install a newer one (macOS: brew install python), then: make install PYTHON=python3.12" >&2; exit 1; }
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --quiet --disable-pip-version-check --require-hashes -r requirements-dev.txt
	.venv/bin/pip install --quiet --disable-pip-version-check --require-hashes -r requirements-lint.txt
	.venv/bin/pip install --quiet --disable-pip-version-check --require-hashes -r requirements-drift.txt
	$(MAKE) install-git

check: ## policy, spec and sealed-bundle validation (what the pre-commit hook and CI run)
	$(PY) -I -P tools/foundation/launch.py tools.house check

words-init: ## create the empty, untracked private-word list of this clone
	$(PY) -m tools.house words init

words-check: ## screen tracked files and all history for the private words
	$(PY) -m tools.house words check

trust-check: ## do the access-deciding files changed since origin/main carry an owner signature (CI: Trust approval)
	$(PY) -I tools/house/trust.py check

approve-trust: ## (owner) HEAD=origin/<branch> KEY=~/.ssh/<hardware key>  from main: sign a protected change (needs a touch)
	$(PY) -I tools/house/trust.py sign --head "$$HEAD" --key "$$KEY"

codeowners: ## (decision 2, option A) A=@first B=@second  print .github/CODEOWNERS
	@$(PY) -m tools.house codeowners "$(A)" "$(B)"

test: ## unit tests
	$(PY) -m unittest discover -s tests

houses: ## list the houses
	$(PY) -m tools.house houses

show: ## one element and what refers to it: make show ID=rm-kitchen [HOUSE=example]
	$(PY) -m tools.house show $(if $(HOUSE),--house $(HOUSE)) $(ID)

refs: ## what refers to an element: make refs ID=cir-07 [HOUSE=example]
	$(PY) -m tools.house refs $(if $(HOUSE),--house $(HOUSE)) $(ID)

list: ## elements, all or one kind: make list [KIND=rooms] [HOUSE=example]
	$(PY) -m tools.house list $(if $(HOUSE),--house $(HOUSE)) $(KIND)

export: ## the plain spec as JSON on stdout (refuses a spec that fails check): make export [HOUSE=example] [STATE=kitchen-reno]
	@$(PY) -m tools.house export $(if $(HOUSE),--house $(HOUSE)) $(if $(STATE),--state $(STATE))

plan: ## one level as an SVG floor plan on stdout: make plan [HOUSE=example] [LEVEL=lv-1] [STATE=kitchen-reno]
	@$(PY) -m tools.house plan $(if $(HOUSE),--house $(HOUSE)) $(if $(LEVEL),--level $(LEVEL)) $(if $(STATE),--state $(STATE))

dxf: ## one level as a CAD drawing on stdout, 1 unit = 1 mm: make -s dxf [HOUSE=example] [LEVEL=lv-1] [STATE=kitchen-reno]
	@$(PY) -m tools.house dxf $(if $(HOUSE),--house $(HOUSE)) $(if $(LEVEL),--level $(LEVEL)) $(if $(STATE),--state $(STATE))

gltf: ## a 3D model in build/: make gltf [HOUSE=example] [STATE=kitchen-reno] [OUT=file.glb]
	@$(PY) -m tools.house gltf $(if $(HOUSE),--house $(HOUSE)) $(if $(STATE),--state $(STATE)) $(if $(OUT),--out "$(OUT)")

ifc: ## a building model for architects' programs in build/: make ifc [HOUSE=example] [STATE=kitchen-reno] [OUT=file.ifc]
	@$(PY) -m tools.house ifc $(if $(HOUSE),--house $(HOUSE)) $(if $(STATE),--state $(STATE)) $(if $(OUT),--out "$(OUT)")

quantities: ## one CSV table on stdout: make quantities TABLE=rooms|walls|openings|materials|roofs [HOUSE=example] [STATE=kitchen-reno]
	@$(PY) -m tools.house quantities $(if $(HOUSE),--house $(HOUSE)) $(if $(STATE),--state $(STATE)) --table "$(TABLE)"

state-diff: ## ids a future state adds, changes, removes and touches: make state-diff STATE=kitchen-reno [HOUSE=example]
	@$(PY) -m tools.house state-diff $(if $(HOUSE),--house $(HOUSE)) --state "$(STATE)"

new-house: ## the empty skeleton of a house, no data and no keys: make new-house ID=<label> [NAME="Plain words"]
	$(PY) -m tools.house new-house $(if $(NAME),--name '$(subst ','\'',$(NAME))') '$(subst ','\'',$(ID))'

new: ## stub element that fails check until filled in: make new KIND=rooms ID=rm-den [HOUSE=example]
	$(PY) -m tools.house new $(if $(HOUSE),--house $(HOUSE)) $(KIND) $(ID)

inv: ## what is stored where: make inv ARGS="find hdmi" [HOUSE=example]  (also ls, where, add, mv, count, lend, rm, check)
	$(PY) -m tools.house inv $(if $(HOUSE),--house $(HOUSE)) $(ARGS)

# Sealed bundles (docs/foundation.md, docs/keys-runbook.md): seal, unlock, lock, backup, approve, add-yubikey, recovery-key,
# verify-backup and agent-key come from the shared foundation.mk.
include foundation.mk
