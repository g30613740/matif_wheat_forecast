.DEFAULT_GOAL := all

PYTHON ?= python3
VENV_PYTHON := .venv/bin/python

.PHONY: setup load-support collect parse-wasde db train forecast agent test all

setup:
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install --upgrade pip
	$(VENV_PYTHON) -m pip install -e '.[dev]'

load-support:
	$(VENV_PYTHON) -m wheat.parsers.support

collect:
	$(VENV_PYTHON) -m wheat.collectors

parse-wasde:
	$(VENV_PYTHON) -m wheat.collectors.wasde

test:
	$(VENV_PYTHON) -m pytest

db train forecast agent all:
	@echo "Цель '$@' ещё не реализована."
