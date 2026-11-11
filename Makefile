.PHONY: test lint datasets detect lab capture clean

test:
	pytest

lint:
	ruff check .

# Build the labelled fault/attack datasets, learn the baseline profile, and regenerate
# docs/security/detection_results.md.
datasets:
	python tools/make_datasets.py --evaluate

# Run the detection rules over one telemetry file. Override FILE and RULES, e.g.
#   make detect FILE=out/datasets/packet_loss.telemetry.jsonl RULES=R01,R04
FILE ?= out/datasets/packet_loss.telemetry.jsonl
detect:
	python -m haulsim detect $(FILE) $(if $(RULES),--rules $(RULES),)

# Run the live lab with Modbus on, and the HMI client's normal traffic alongside it.
# Override SCENARIO and SPEED, e.g. make lab SCENARIO=config/scenario_baseline.yaml SPEED=20
SCENARIO ?= config/scenario_xl.yaml
SPEED ?= 5
lab:
	python -m haulsim live $(SCENARIO) --speed $(SPEED) --modbus

# Capture the lab's Modbus/TCP traffic. Needs tshark or tcpdump; see lab/README.md.
# Override NAME, IFACE, PORT, e.g. make capture NAME=baseline IFACE=lo
NAME ?= capture
IFACE ?= lo
PORT ?= 5020
capture:
	bash lab/capture.sh $(NAME) $(IFACE) $(PORT)

clean:
	rm -rf out .pytest_cache .ruff_cache
