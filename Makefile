.DEFAULT_GOAL := all

PYTHON ?= python3
VENV_PYTHON := .venv/bin/python

.PHONY: setup load-support collect parse-wasde db train forecast agent test all

setup:
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install --upgrade pip
	$(VENV_PYTHON) -m pip install -e '.[dev]'

test:
	$(VENV_PYTHON) -m pytest

load-support collect parse-wasde db train forecast agent all:
	@echo "Цель '$@' ещё не реализована."
