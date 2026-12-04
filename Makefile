# Makefile — solo-dm
#
# Prerequisites: uv (https://docs.astral.sh/uv/), Node.js (for markdownlint), Ollama.
# Pass extra arguments with ARGS="...", e.g. make play ARGS="--scenario scenarios/example --variant heist-watch"

.PHONY: all install lint test play import check bakeoff clean help

all: lint test

##@ Setup

install: ## Install Python dependencies and markdownlint-cli
	uv sync
	npm install -g markdownlint-cli

##@ Quality

lint: ## Lint Markdown and Python
	markdownlint "**/*.md" --ignore node_modules --ignore .venv --ignore .superpowers --ignore local --ignore scenarios/local --config .markdownlint.yml
	uv run ruff check
	uv run ruff format --check

test: ## Run the test suite
	uv run pytest

##@ Play

play: ## Run a session: make play ARGS="--scenario DIR --variant ID"
	uv run solo-dm play $(ARGS)

import: ## Draft a scenario: make import ARGS="FILES... --name NAME"
	uv run solo-dm import $(ARGS)

check: ## Validate a scenario: make check ARGS="DIR"
	uv run solo-dm check $(ARGS)

bakeoff: ## Compare models: make bakeoff ARGS="--models a,b"
	uv run solo-dm bakeoff $(ARGS)

##@ Housekeeping

clean: ## Remove caches
	rm -rf .pytest_cache .ruff_cache
	find . -name __pycache__ -type d -not -path "./.venv/*" -prune -exec rm -rf {} +

help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "Usage:\n  make \033[36m<target>\033[0m\n"} \
		/^[a-zA-Z_-]+:.*?##/ { printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2 } \
		/^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) }' $(MAKEFILE_LIST)
