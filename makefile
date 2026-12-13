PYTHON ?= python
DOC_MODULES = transform_pipeline.pipeline transform_pipeline.quadrant_pipeline \
	transform_pipeline.io.readers.cls_sgm transform_pipeline.stitching.coordinate \
	transform_pipeline.stitching.mosaic transform_pipeline.xanes.discovery \
	transform_pipeline.xanes.processing transform_pipeline.gis_export.geotiff_products

.PHONY: help init lint format test check docs

help:
	@echo "make init    Install the project and review tools in the active environment"
	@echo "make check   Run Ruff and pytest"
	@echo "make docs    Generate API documentation in docs/"
	@echo "make lint    Run Ruff"
	@echo "make format  Format Python files with Ruff"
	@echo "make test    Run pytest"

init:
	$(PYTHON) -m pip install -e ".[test,docs]"

lint:
	$(PYTHON) -m ruff check .

format:
	$(PYTHON) -m ruff format .

test:
	$(PYTHON) -m pytest -q

check: lint test

docs:
	$(PYTHON) -m pdoc -o docs $(DOC_MODULES)
