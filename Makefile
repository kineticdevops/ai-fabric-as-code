.PHONY: setup test generate free-lab check
setup:
	python3 -m venv .venv && .venv/bin/pip install -q pyyaml pytest jsonschema
test:
	python3 -m pytest -q
generate:
	python3 fabric/generate.py

free-lab:
	scripts/try-free-lab.sh up
check:
	scripts/try-free-lab.sh check
