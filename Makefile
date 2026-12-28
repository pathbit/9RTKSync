# legacy-name
.PHONY: inference-network rede-de-inferencia setup test test-container venv run status docker-build docker-run clean

# Creates .env from .env.example. Never overwrites an existing .env: it holds
# your secrets, and a careless `make setup` must not erase them.
# docker compose reads that .env by itself, since it sits next to the compose.
# The inference network is shared by the three gateways and declared as external
# in all three composes -- external precisely so that none of the stacks owns
# it: any one can come up first, and taking one down does not take the network
# with it. The price is that it must exist before the first `up`, and compose
# only says "network declared as external, but could not be found".
inference-network:
	@docker network inspect rtk-inference-net >/dev/null 2>&1 \
		|| docker network create rtk-inference-net >/dev/null \
		&& echo "network rtk-inference-net ready."

# legacy-name: the old target still works
rede-de-inferencia: inference-network

setup: inference-network
	@if [ -f .env ]; then \
		echo ".env already exists — preserved."; \
	else \
		cp .env.example .env; \
		echo ".env created from .env.example."; \
	fi
	@echo ""
	@echo "Fill in these in .env before bringing up the stack:"
	@grep -nE '^[A-Z_]+=$$' .env | sed 's/^/   line /' || echo "   (nothing required left blank)"
	@echo ""
	@echo "The dashboard uses DASHBOARD_USER and DASHBOARD_PASSWORD. With no password set,"
	@echo "the first sign-in uses the recovery credential generated at boot."


VENV ?= .venv
PYTHON ?= $(shell which $(VENV)/bin/python3 2>/dev/null || which python3 2>/dev/null)

# Run tests: uses local virtualenv if present; otherwise runs inside Docker container
test:
	@if [ -x "$(VENV)/bin/python3" ]; then \
		echo "Running tests in local virtual environment ($(VENV))..."; \
		PYTHONPATH=src $(VENV)/bin/python3 -m unittest discover -s tests -p "test_*.py"; \
	elif command -v python3 >/dev/null 2>&1; then \
		echo "Running tests with host python3..."; \
		PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py"; \
	else \
		echo "Local Python not found. Running tests in Docker container..."; \
		$(MAKE) test-container; \
	fi

# Run tests strictly inside Docker container (zero host dependencies other than Docker)
test-container:
	docker run --rm -v "$$(pwd)":/app -w /app -e PYTHONPATH=/app/src python:3.14-alpine python3 -m unittest discover -s tests -p "test_*.py"

venv:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -e .

run:
	PYTHONPATH=src $(PYTHON) -m nine_rtksync.cli --daemon

status:
	PYTHONPATH=src $(PYTHON) -m nine_rtksync.cli --status

docker-build:
	docker build -t 9rtksync:latest -t ghcr.io/pathbit/9rtksync:latest .

# Binding to 127.0.0.1 is not a detail: this dashboard reads the gateway database
# and shows the health of the credentials. Without the prefix, "-p PORT:9090"
# publishes on EVERY interface -- the cafe Wi-Fi, the office VLAN -- while this
# repo's composes publish on loopback only. Comment OUTSIDE the recipe: a line
# starting with # inside a target goes to the shell and shows up in the output.
docker-run:
	docker run --rm -it --name 9rtk-sync -p 127.0.0.1:9091:9090 9rtksync:latest

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
