PYTHON ?= python3
.PHONY: setup up down logs doctor

setup:
	$(PYTHON) scripts/lab.py setup

up: setup
	$(PYTHON) scripts/lab.py up

down logs:
	$(PYTHON) scripts/lab.py $@

doctor:
	$(PYTHON) scripts/af doctor
