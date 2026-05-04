PYTHON    := python3
WORKDIR   := $(shell pwd)
SERVER_PY := scripts/server.py
SERVER    := deipneus

.PHONY: install start stop restart status logs deploy-personality install-skills help

## ── Setup

install:
	@echo "=== Installing the Deipneus personality ==="
	$(PYTHON) scripts/setup_personality.py --force
	@echo ""
	@echo "=== Installing Deipneus skills ==="
	bash scripts/install-deipneus-skills.sh install
	@echo ""
	@echo "=== Installing system service ==="
	sudo bash scripts/install-deipneus-service.sh
	@echo ""
	@echo "=== Installing backup timer ==="
	sudo bash scripts/install-deipneus-backup-timer.sh
	@echo ""
	@echo "Done. Deipneus is installed, the personality is registered in Hermes,"
	@echo "skills are symlinked into Hermes, systemd will start the server on boot,"
	@echo "and daily DB backups are enabled."

install-skills:
	@bash scripts/install-deipneus-skills.sh install
	@echo ""
	@echo "Access:  http://localhost:8686"
	@echo "Status:  systemctl status deipneus"
	@echo "Logs:    journalctl -u deipneus -f"

deploy-personality:
	@$(PYTHON) scripts/setup_personality.py --force

## ── Process control

start:
	sudo systemctl start $(SERVER)

stop:
	sudo systemctl stop $(SERVER)

restart:
	sudo systemctl restart $(SERVER)

status:
	sudo systemctl status $(SERVER) --no-pager

logs:
	journalctl -u $(SERVER) -f

## ── Quick test (bypass systemd, foreground)

run:
	$(PYTHON) server.py

clean:
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name '*.pyc' -delete 2>/dev/null || true
	@echo "Cleaned."

help:
	@echo "Deipneus — targets:"
	@echo ""
	@echo "  make install          Full first-time install (personality + skills + systemd + backup timer)"
	@echo "  make install-skills   Symlink Deipneus skills into Hermes"
	@echo "  make restart          Restart the running server"
	@echo "  make start            Start the server"
	@echo "  make stop             Stop the server"
	@echo "  make status           Show service status"
	@echo "  make logs             Follow live service logs"
	@echo "  make run              Run server in foreground (dev)"
	@echo "  make deploy-personality  Re-register the Deipneus personality in Hermes"
	@echo "  make clean            Remove __pycache__ and .pyc"
