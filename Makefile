.DEFAULT_GOAL := all

PYTHON ?= python3
VENV_PYTHON := .venv/bin/python
FORECAST_CSV := data/processed/matif_forecast.csv
CBR_AS_OF ?=

.PHONY: setup load-support collect collect-matif-futures parse-wasde backtest backtest-horizons backtest-annual backtest-brent backtest-fx backtest-factors backtest-models backtest-futures db train train-wasde forecast forecast-path agent test all

setup:
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install --upgrade pip
	$(VENV_PYTHON) -m pip install -e '.[dev]'

load-support:
	$(VENV_PYTHON) -m wheat.parsers.support

collect:
	$(VENV_PYTHON) -m wheat.collectors $(if $(CBR_AS_OF),--cbr-as-of "$(CBR_AS_OF)")

collect-matif-futures:
	$(VENV_PYTHON) -m wheat.collectors.matif_futures

parse-wasde:
	$(VENV_PYTHON) -m wheat.collectors.wasde

backtest:
	$(VENV_PYTHON) -m wheat.models.baseline

backtest-horizons:
	$(VENV_PYTHON) -m wheat.models.horizons

backtest-annual:
	$(VENV_PYTHON) -m wheat.models.annual

backtest-brent:
	$(VENV_PYTHON) -m wheat.models.brent

backtest-fx:
	$(VENV_PYTHON) -m wheat.models.fx

backtest-factors:
	$(VENV_PYTHON) -m wheat.models.factors

backtest-models:
	OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 $(VENV_PYTHON) -m wheat.models.model_comparison

backtest-futures:
	OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 $(VENV_PYTHON) -m wheat.models.futures_comparison

train:
	$(VENV_PYTHON) -m wheat.models.train

train-wasde:
	$(VENV_PYTHON) -m wheat.models.train --wasde

forecast:
	$(VENV_PYTHON) -m wheat.models.forecast

forecast-path:
	OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 $(VENV_PYTHON) -m wheat.models.factor_path --output $(FORECAST_CSV)

db:
	$(VENV_PYTHON) -c 'from wheat.db.schema import init_db; init_db()'

agent:
	$(VENV_PYTHON) -m wheat.agent --forecast $(FORECAST_CSV)

test:
	$(VENV_PYTHON) -m pytest

all:
	$(MAKE) load-support
	$(MAKE) collect
	$(MAKE) parse-wasde
	$(MAKE) forecast-path
