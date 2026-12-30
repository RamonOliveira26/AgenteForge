PYTHON ?= python3
STEP ?= 010
PHASE ?= 1
.PHONY: setup up down logs doctor check verify demo smoke test-runtime

setup:
	$(PYTHON) scripts/quality.py setup

identity: setup
	$(PYTHON) scripts/lab.py identity

up: setup
	$(PYTHON) scripts/lab.py up

down logs:
	$(PYTHON) scripts/lab.py $@

doctor:
	$(PYTHON) scripts/af doctor

test-runtime:
	$(PYTHON) scripts/check_runtime.py

check:
	$(PYTHON) scripts/quality.py check $(STEP)

verify:
	$(PYTHON) scripts/quality.py verify $(PHASE)

demo: up
	$(PYTHON) scripts/quality.py smoke

smoke:
	$(PYTHON) scripts/quality.py smoke
