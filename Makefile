PYTHON ?= $(if $(wildcard venv/bin/python),venv/bin/python,python3)
# Extra pytest arguments, e.g. make test ARGS="-k 4255 -v"
ARGS ?=
# Release version. Defaults to the current version with the patch number bumped.
CURRENT := $(shell sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
VERSION ?= $(shell echo $(CURRENT) | awk -F. '{print $$1"."$$2"."$$3+1}')

.PHONY: test deploy
test:
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -m pytest -p no:cacheprovider test $(ARGS)

deploy:
	@test -z "$$(git status --porcelain --untracked-files=no)" || { echo "commit or stash tracked changes first" >&2; exit 1; }
	@! git rev-parse -q --verify "refs/tags/v$(VERSION)" >/dev/null || { echo "tag v$(VERSION) already exists" >&2; exit 1; }
	sed -i 's/^version = ".*"/version = "$(VERSION)"/' pyproject.toml
	git add pyproject.toml
	git commit -m "Release v$(VERSION)"
	git tag -a "v$(VERSION)" -m "Release v$(VERSION)"
	rm -rf dist
	$(PYTHON) -m pip wheel --no-deps --wheel-dir dist .
