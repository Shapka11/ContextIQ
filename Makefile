PYTHON ?= python3
VENV := .venv/bin/python

.PHONY: ml-setup data train train-fast data-fast evaluate up down asr-model test portable
ml-setup:
	$(PYTHON) -m venv .venv
	$(VENV) -m pip install -r ml/requirements.txt

data:
	$(VENV) -m ml.cli data $(ARGS)

train:
	$(VENV) -m ml.cli train $(ARGS)

data-fast:
	$(VENV) -m ml.cli data --audio-limit 2000

train-fast:
	$(VENV) -m ml.cli train --epochs 3 --batch-size 64 $(ARGS)

evaluate:
	$(VENV) -m ml.cli evaluate $(ARGS)

asr-model:
	$(VENV) -m ml.cli asr-model $(ARGS)

up:
	./start.sh

down:
	docker compose --profile local down

portable:
	@if [ -f .local/ml/models/manifest.json ]; then $(VENV) scripts/package_weights.py; fi
	$(PYTHON) scripts/package_portable.py

test:
	PYTHONPATH=ai-service:. $(VENV) -m pytest ai-service/tests ml/tests
	dotnet test backend/ContextIQ.sln
	npm --prefix frontend test
