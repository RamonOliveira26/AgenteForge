PYTHON ?= python3
STEP ?= 010
PHASE ?= 1
.PHONY: demo-incident setup up down logs doctor check verify demo smoke test-runtime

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

demo-incident:
	$(PYTHON) scripts/demo_incident.py

test-runtime:
	$(PYTHON) scripts/check_runtime.py

check:
	$(PYTHON) scripts/quality.py check $(STEP)

verify:
	$(PYTHON) scripts/quality.py verify $(PHASE)

.PHONY: demo-real

demo: setup
	$(PYTHON) scripts/quality.py demo

demo-real: setup
	$(PYTHON) scripts/quality.py demo-real

smoke:
	$(PYTHON) scripts/quality.py smoke

.PHONY: supply-chain
supply-chain:
	$(PYTHON) scripts/supply.py $(SUPPLY_ARGS)

.PHONY: readiness
readiness:
	$(PYTHON) scripts/quality.py readiness

.PHONY: verify-agentops
verify-agentops:
	$(PYTHON) scripts/check_agentops.py

.PHONY: benchmark-agents
benchmark-agents:
	$(PYTHON) scripts/quality.py benchmark $(BENCH_ARGS)

.PHONY: release-check
THROUGH ?= 100
release-check: check
	$(PYTHON) scripts/quality.py release-check --through $(THROUGH) $(CANDIDATE)
