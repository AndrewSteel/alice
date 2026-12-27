SHELL := /bin/bash

# Root deines Stacks
ROOT ?= /srv/compose

# Liste deiner Stacks (Pfad relativ zu $(ROOT))
STACKS ?= \
  infra \
  infra/gotify \
  infra/watchtower \
  infra/kanboard \
  infra/mqtt \
  data/database \
  data/weaviate \
  automations/n8n \
  communication/alice-auth \
  communication/hassil-parser \
  communication/alice-speech-gateway \
  communication/alice-tts \
  communication/alice-wiki-view \
  communication/alice-session-api \
  communication/alice-finance-api \
  mcps/ha-mcp \
  agent/alice-agent \
  tools/alice-google-connect \
  tools/alice-calendar \
  tools/alice-lists \
  tools/alice-search-tools \
  tools/alice-quote-service \
  etl/alice-ha-sync \
  etl/alice-source-registry \
  etl/alice-file-detection \
  etl/alice-text-extraction \
  etl/alice-document-classify \
  etl/alice-document-database \
  etl/alice-etl-rebuild \
  etl/alice-etl-status \
  etl/alice-dms-folder-api \
  etl/alice-mailbox-api \
  etl/alice-mail-import \
  etl/alice-image-processing \
  etl/alice-thumbnails \
  etl/alice-rag-index \
  etl/alice-wiki-ingest \
  ai/ollama \
  ai/llama-3090 \
  ai/alice-llm-gateway \
  ai/openwebui \
  ai/jupyter

#  ai/whisper \
#    Das Original-Whisper wurde herausgenommen und durch whisper in alice-speech-gateway ersetzt, da es dort besser integriert ist 
#	 (MQTT-Trigger, Audio-Input/Output, etc.). Das Original-Whisper-Image wird nicht mehr gepflegt und hat Probleme mit neueren CUDA-Versionen.

#  automations/alice-mail-reader \
#    Herausgenommen mit PROJ-140: nur der n8n-Workflow alice-mail-api hat ihn noch benutzt (Verschluesseln, Verbindungstest).
#    Abgeloest durch etl/alice-mailbox-api. Code und Workflow-JSON entfernt PROJ-142.

#  automations/dms-extractor-pdf \
#  automations/dms-extractor-ocr \
#  automations/dms-extractor-txt \
#  automations/dms-extractor-office \
#  automations/dms-extractor-image \
#    Herausgenommen am 2026-12-09: nur die alte n8n-DMS-Pipeline hat sie aufgerufen (Workflows deaktiviert).
#    Ersetzt durch alice-text-extraction (PROJ-117) und alice-image-processing (PROJ-125). Entfernen mit PROJ-142.

#  automations/alice-dms-thumbnailer \
#    Herausgenommen am 2026-12-09: ersetzt durch alice-thumbnails; nur noch Vorschaubilder alter Chat-Verläufe
#    (Weaviate-UUID, /api/dms/thumbnail/) hingen daran. Entfernen mit PROJ-142.

# Optional: s=<stack-pfad>, svc=<servicename>, prune=yes
# Beispiele:
#   make restart s=automations/n8n
#   make update s=ai/ollama-3090 svc=ollama
#   make update prune=yes

.PHONY: up down ps logs app-up app-down restart recreate rebuild update update-all pull pull-all health wait prune-old images

networks:
	@echo "Creating networks if not exist..."
# docker compose -f $(ROOT)/infra/networks/compose.yml up -d
# Alternativ direkt über Docker CLI, damit es auch ohne den infra Stack funktioniert:
	@docker network inspect frontend >/dev/null 2>&1 || docker network create frontend
	@docker network inspect backend >/dev/null 2>&1 || docker network create backend
	@docker network inspect automation >/dev/null 2>&1 || docker network create automation
	@docker network inspect llm >/dev/null 2>&1 || docker network create llm
	
up: networks
	@for s in $(STACKS); do \
	  echo ">>> $$s"; \
	  docker compose -f $(ROOT)/$$s/compose.yml up -d --remove-orphans; \
	done

down:
	@for s in $(STACKS); do \
	  echo ">>> $$s"; \
	  docker compose -f $(ROOT)/$$s/compose.yml down; \
	done

ps:
	@for s in $(STACKS); do \
	  echo ">>> $$s"; \
	  docker compose -f $(ROOT)/$$s/compose.yml ps; \
	done

logs:
	@test -n "$(s)" || (echo "Setze s=<stack-pfad>"; exit 1)
	@docker compose -f $(ROOT)/$(s)/compose.yml logs -f --tail=200 $(svc)

app-up:
	@test -n "$(s)" || (echo "Setze s=<stack-pfad>"; exit 1)
	@docker compose -f $(ROOT)/$(s)/compose.yml up -d --remove-orphans $(svc)

app-down:
	@test -n "$(s)" || (echo "Setze s=<stack-pfad>"; exit 1)
	@docker compose -f $(ROOT)/$(s)/compose.yml down $(svc)

# Soft-Restart (Signal). Benutzen, wenn ein Dienst hängt, aber keine Konfigänderung vorliegt.
restart:
	@test -n "$(s)" || (echo "Setze s=<stack-pfad>"; exit 1)
	@echo ">>> restart $(s) $(svc)"
	@docker compose -f $(ROOT)/$(s)/compose.yml restart $(svc)

# Hard-Recreate (sauber für Konfig/Volume-Änderungen)
recreate:
	@test -n "$(s)" || (echo "Setze s=<stack-pfad>"; exit 1)
	@echo ">>> recreate $(s) $(svc)"
	@docker compose -f $(ROOT)/$(s)/compose.yml up -d --force-recreate --remove-orphans $(svc)
	@$(MAKE) wait s=$(s) svc="$(svc)"

# Rebuild + Recreate (für Code-Änderungen in custom Images)
rebuild:
	@test -n "$(s)" || (echo "Setze s=<stack-pfad>"; exit 1)
	@echo ">>> rebuild $(s) $(svc)"
	@docker compose -f $(ROOT)/$(s)/compose.yml build $(svc)
	@docker compose -f $(ROOT)/$(s)/compose.yml up -d --force-recreate --remove-orphans $(svc)
	@$(MAKE) wait s=$(s) svc="$(svc)"

# Update für EINEN Stack oder EINEN Service: pull → up → wait → optional prune
update:
	@test -n "$(s)" || (echo "Setze s=<stack-pfad>"; exit 1)
	@echo ">>> update $(s) $(svc)"
	@docker compose -f $(ROOT)/$(s)/compose.yml pull $(svc)
	@docker compose -f $(ROOT)/$(s)/compose.yml up -d --no-deps --remove-orphans $(svc)
	@$(MAKE) wait s=$(s) svc="$(svc)"
ifneq ($(prune),)
	@$(MAKE) prune-old
endif

# Update für ALLE Stacks
update-all:
	@for s in $(STACKS); do \
	  echo ">>> update $$s"; \
	  docker compose -f $(ROOT)/$$s/compose.yml pull; \
	  docker compose -f $(ROOT)/$$s/compose.yml up -d --no-deps --remove-orphans; \
	done
	@$(MAKE) wait
ifneq ($(prune),)
	@$(MAKE) prune-old
endif

pull:
	@test -n "$(s)" || (echo "Setze s=<stack-pfad>"; exit 1)
	@docker compose -f $(ROOT)/$(s)/compose.yml pull $(svc)

pull-all:
	@for s in $(STACKS); do \
	  echo ">>> pull $$s"; \
	  docker compose -f $(ROOT)/$$s/compose.yml pull; \
	done

# Health-Check: wartet bis alles healthy oder 60 * 5s
wait:
	@STACK="$(s)"; SVC="$(svc)"; \
	FILE="$(ROOT)/$${STACK}/compose.yml"; \
	if [ -z "$$STACK" ]; then \
	  for st in $(STACKS); do \
	    echo ">>> wait $$st"; \
	    $(MAKE) health s=$$st svc="$(svc)"; \
	  done; \
	else \
	  $(MAKE) health s=$$STACK svc="$$SVC"; \
	fi

health:
	@FILE="$(ROOT)/$(s)/compose.yml"; SVC="$(svc)"; \
	echo ">>> health $(s) $${SVC:-<all>}"; \
	for i in {1..60}; do \
	  UNHEALTHY=$$(docker compose -f $$FILE ps --format json $$SVC \
	    | jq -r '.[] | select(.Health!="healthy" and .State=="running") | .Name' \
	    | wc -l); \
	  STARTING=$$(docker compose -f $$FILE ps --format json $$SVC \
	    | jq -r '.[] | select(.State=="starting") | .Name' \
	    | wc -l); \
	  if [ "$$UNHEALTHY" -eq 0 ] && [ "$$STARTING" -eq 0 ]; then \
	    echo ">>> healthy: $(s) $${SVC:-all}"; exit 0; \
	  fi; \
	  sleep 5; \
	done; \
	echo "!!! timeout: $(s) $${SVC:-all} nicht healthy"; \
	docker compose -f $$FILE ps; \
	exit 1

# Entfernt dangling Images nach Updates
prune-old:
	@docker image prune -f

images:
	@docker images --format 'table {{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}'
