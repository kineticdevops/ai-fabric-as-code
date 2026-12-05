.PHONY: test generate
test:
	python3 -m pytest -q
generate:
	python3 fabric/generate.py
