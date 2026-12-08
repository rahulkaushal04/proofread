PY   ?= .venv/bin/python
RAW  := data/raw
FTP  := https://ftp.ncbi.nlm.nih.gov/pub

.DEFAULT_GOAL := help
.PHONY: help install test data store flags results web

help:               ## list the commands
	@echo "Proofread: make <command>"
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | awk -F'\t' '{printf "  %-10s %s\n", $$1, $$2}'

install:            ## create .venv and install proofread with its test tools (needs uv), and fetch the store (needs git-lfs)
	uv venv -q --allow-existing --python 3.12 .venv && uv pip install -q --python .venv -e '.[dev]'
	@if command -v git-lfs >/dev/null; then git lfs pull 2>/dev/null || true; \
	else echo "git-lfs is not installed: install it, then run 'git lfs pull' to get data/proofread.rl"; fi

$(PY):
	@$(MAKE) --no-print-directory install

test: | $(PY)       ## run the tests
	$(PY) -m pytest -q

data:               ## download the five public sources into data/raw (about 900 MB)
	mkdir -p $(RAW)
	curl -sS -o $(RAW)/submission_summary.txt.gz $(FTP)/clinvar/tab_delimited/submission_summary.txt.gz
	curl -sS -o $(RAW)/variant_summary.txt.gz $(FTP)/clinvar/tab_delimited/variant_summary.txt.gz
	curl -sS -o $(RAW)/MedGenIDMappings.txt.gz $(FTP)/medgen/MedGenIDMappings.txt.gz
	curl -sSL -o $(RAW)/mondo.obo https://purl.obolibrary.org/obo/mondo.obo
	curl -sSL -o $(RAW)/gv.csv https://search.clinicalgenome.org/kb/gene-validity/download

store: | $(PY)      ## rebuild data/proofread.rl from data/raw
	$(PY) -m proofread.build $(RAW) data/proofread.rl

flags: | $(PY)      ## fetch ClinGen's flag reasons from ClinVar into data/ (about 5 minutes)
	$(PY) -m proofread.results fetch-flags $(RAW)

results: | $(PY)    ## recompute RESULTS.md from the store
	$(PY) -m proofread.results > RESULTS.md

web: | $(PY)        ## export docs/kb.json for the browser page
	$(PY) -m proofread.web docs/kb.json
