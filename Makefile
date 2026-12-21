PYTHON ?= $(if $(wildcard venv/bin/python),venv/bin/python,python3)
# Extra pytest arguments, e.g. make test ARGS="-k 4255 -v"
ARGS ?=

.PHONY: test
test:
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -m pytest -p no:cacheprovider test $(ARGS)
