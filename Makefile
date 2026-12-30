PY ?= .venv/bin/python

.PHONY: help install check test houses show refs list new new-house export plan dxf gltf ifc quantities unmeasured wind state-diff study inv words-init words-check trust-check approve-trust codeowners

help: ## list the targets
	@awk -F':.*## ' 'BEGIN{n=split("seal unlock lock approve add-yubikey remove-key remove-owner recovery-key agent-key approve-trust foundation-update",o," "); for(i=1;i<=n;i++) own[o[i]]=1} /^[a-z-]+:.*## /{printf "  %-17s %s%s\n", $$1, ($$1 in own ? "(owner) " : ""), $$2}' $(MAKEFILE_LIST)
	@echo '  HOUSE=<id> names the house, from show to inv (HOUSE=example is the fictional one); STATE=<id> a future state, from show to state-diff.'

PYTHON ?= python3
TOOL = $(PY) -m tools.house
IN = $(if $(HOUSE),--house $(HOUSE))
AS = $(IN) $(if $(STATE),--state $(STATE))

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
	$(TOOL) words init

words-check: ## screen tracked files and all history for the private words
	$(TOOL) words check

trust-check: ## do the access-deciding files changed since origin/main carry an owner signature (CI: Trust approval)
	$(PY) -I tools/house/trust.py check

approve-trust: ## HEAD=origin/<branch> KEY=~/.ssh/<hardware key>  sign a protected change, from main (needs a touch)
	$(PY) -I tools/house/trust.py sign --head "$$HEAD" --key "$$KEY"

codeowners: ## A=@first B=@second  print .github/CODEOWNERS for owner decision 2, option A
	@$(TOOL) codeowners "$(A)" "$(B)"

test: ## unit tests
	$(PY) -m unittest discover -s tests

houses: ## list the houses
	@$(TOOL) houses

show: ## ID=rm-kitchen  one element and what refers to it
	@$(TOOL) show $(AS) $(if $(ID),"$(ID)")

refs: ## ID=cir-07  what refers to an element
	@$(TOOL) refs $(AS) $(if $(ID),"$(ID)")

list: ## [KIND=rooms]  the elements, all or of one kind
	@$(TOOL) list $(AS) $(if $(KIND),"$(KIND)")

export: ## the plain spec as JSON on stdout (this and all down to study refuse a spec that fails check)
	@$(TOOL) export $(AS)

plan: ## [LEVEL=lv-1]  one level as an SVG floor plan on stdout
	@$(TOOL) plan $(AS) $(if $(LEVEL),--level $(LEVEL))

dxf: ## [LEVEL=lv-1]  one level as a CAD drawing on stdout, 1 unit = 1 mm
	@$(TOOL) dxf $(AS) $(if $(LEVEL),--level $(LEVEL))

gltf: ## [OUT=file.glb]  a 3D model, in build/ by default
	@$(TOOL) gltf $(AS) $(if $(OUT),--out "$(OUT)")

ifc: ## [OUT=file.ifc]  a building model for architects' programs, in build/ by default
	@$(TOOL) ifc $(AS) $(if $(OUT),--out "$(OUT)")

quantities: ## TABLE=<name>  one CSV table on stdout, of rooms, walls and more: without TABLE it lists them
	@$(TOOL) quantities $(AS) --table "$(TABLE)"

unmeasured: ## what nobody has measured yet, by place
	@$(TOOL) unmeasured $(AS)

wind: ## LOW="45 m/s" [HIGH="60 m/s"] TERRAIN=sea|open|suburban  what a study makes of a wind on each part of a house on posts
	@$(TOOL) wind $(AS) --speed "$(LOW)" $(if $(HIGH),"$(HIGH)") --terrain "$(TERRAIN)"

state-diff: ## the ids that the future state STATE adds, changes, removes and touches
	@$(TOOL) state-diff $(AS)

study: ## STUDY=<name> [ARGS=--json]  how states compare under assumed loads (also --members, --verify); no proof that a support is safe
	@$(TOOL) study $(IN) --study "$(STUDY)" $(ARGS)

new-house: ## ID=<label> [NAME="Plain words"]  the empty skeleton of a house, no data and no keys
	$(TOOL) new-house $(if $(NAME),--name '$(subst ','\'',$(NAME))') '$(subst ','\'',$(ID))'

new: ## KIND=rooms ID=rm-den  add a stub of an element, which fails check until it is filled in
	@$(TOOL) new $(IN) $(if $(KIND),"$(KIND)") $(if $(ID),"$(ID)")

inv: ## ARGS="find hdmi"  what is stored where (also ls, where, add, mv, count, lend, return, rm, check)
	@$(TOOL) inv $(IN) $(ARGS)

# Sealed bundles (docs/foundation.md, docs/keys-runbook.md): seal, unlock, lock, backup, approve, add-yubikey, recovery-key,
# verify-backup and agent-key come from the shared foundation.mk.
include foundation.mk
