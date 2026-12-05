.PHONY: setup test generate
setup:
	python3 -m venv .venv && .venv/bin/pip install -q pyyaml pytest
test:
	python3 -m pytest -q
generate:
	python3 fabric/generate.py
