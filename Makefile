.PHONY: run test local-run local-test

IMAGE ?= bondengine
PYTHON ?= python

run:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

test:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE) python -m pytest -q

local-run:
	$(PYTHON) -m bondengine demo

local-test:
	$(PYTHON) -m pytest -q
