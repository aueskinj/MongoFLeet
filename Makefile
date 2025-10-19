PYTHON ?= python3

.PHONY: install lint typecheck test check

install:
	$(PYTHON) -m pip install -e "packages/fleet-core[docker,mongodb]" pytest ruff mypy types-PyYAML

lint:
	ruff check .
	ruff format --check .

typecheck:
	mypy packages/fleet-core/src

test:
	pytest

check: lint typecheck test
