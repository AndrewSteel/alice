# CLAUDE.md

## Behavioral guidelines to reduce common LLM coding mistakes

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

### Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

### Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

### Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

### Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:

```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

## Project Overview

**Alice** is a local-first, AI-first, speech-first personal assistant and smart home controller. All inference runs on local hardware via Ollama (qwen3:14b). Access is only via VPN.

Docs are in German; code comments and commit messages should be in English.

→ **See `README.md`** for architecture, infrastructure, Docker services, n8n workflows, DMS pipeline, and full feature list.

### Language Conventions

- **Product-internal language is English**: container names, frontend code, n8n workflow/node names, database identifiers (tables, columns, etc.), code comments, commit messages.
- **Frontend must support i18n**: no hardcoded user-facing strings, route them through the i18n layer.
- **LLM output** (Alice's assistant responses and intermediate output shown to the user, e.g. tool status) must follow the user's configured language setting, not be hardcoded. Exception: the model's thinking may stay in its own language (usually English) — no language rule for it, no translation (decided 2026-12-22: forcing it is unreliable and costs tokens).
- **Feature documentation** in `features/PROJ-XX-*/` (and the history in `features/old/`) is written in German.
- **Communication between the user and Claude Code** happens in German.

---

## Development Commands

### Frontend (React/Next.js)

```bash
cd frontend && npm ci          # Install dependencies
cd frontend && npm run build   # Build for production
./scripts/deploy-frontend.sh   # Build + deploy to nginx html/
cp scripts/sync-compose.example.sh scripts/sync-compose.sh   # First time, then set your host
./scripts/sync-compose.sh      # Sync compose files to production server
```

### Database

```bash
# Apply consolidated schema
docker exec -i postgres psql -U user -d alice < sql/init-schema.sql

# Seed users (copy example, edit, then run)
cp sql/seed-users.example.sql sql/seed-users.sql
docker exec -i postgres psql -U user -d alice < sql/seed-users.sql

# Initialize Weaviate collections
./scripts/init-weaviate-schema.sh
```

### n8n Workflows

Workflows are stored as JSON in `workflows/`. Don't deploy n8n-workflows directly — tell the user: `Deploy n8n-workflow {name}`.

Primary chat endpoint: `POST /api/stream/chat` (alice-agent).
Legacy fallback: `POST /webhook/alice` (alice-chat-handler n8n workflow).

Logging: never use `console.log` in n8n workflows (Code/Function nodes) — it only surfaces in the browser log. Use `winston` instead; the required settings are already present in `docker/compose/automations/n8n/compose.yml`.

### Docker

Each service has its own folder `docker/compose/<component>/<service>/` (compose.yml, Dockerfile, code, tests). Components:

| Folder           | Contents                                                                 |
| ---------------- | ------------------------------------------------------------------------ |
| `ai/`            | LLM/speech inference: llama-3090, ollama, openwebui, jupyter, alice-llm-gateway |
| `infra/`         | nginx, prometheus, gotify, kanboard, watchtower, mqtt                    |
| `data/`          | database (PostgreSQL, Redis), weaviate                                   |
| `etl/`           | ETL pipeline: source registry, detection, extraction, classification, RAG/wiki ingest, thumbnails, mail import, ha-sync, etl-rebuild/-status, plus the WebApp APIs that configure the pipeline (alice-dms-folder-api, alice-mailbox-api) |
| `communication/` | voice and WebApp access: alice-speech-gateway, alice-tts, hassil-parser, alice-auth, alice-wiki-view, alice-session-api |
| `agent/`         | alice-agent, alice-agent-eval                                            |
| `tools/`         | tool services called by the agent or by other services: alice-calendar, alice-lists, alice-search-tools, alice-google-connect, alice-quote-service |
| `mcps/`          | MCP servers: ha-mcp                                                      |
| `automations/`   | n8n and legacy services that fit nowhere else (removed with PROJ-142)    |

A WebApp API belongs to the component of the domain it serves (pipeline settings → `etl/`, chat sessions → `communication/`), never to `tools/` just because the WebApp calls it.

Use `./scripts/sync-compose.sh` to sync compose files to the server. First time: copy `docker/compose/nas-volumes.example.yml` to `nas-volumes.yml` and list your NAS shares (gitignored, included via `extends` by the ETL containers and n8n).

---

## Code Reference

### Frontend source structure (`frontend/src/`)

- `components/Auth/` — AuthProvider (Context), LoginScreen, ProtectedRoute
- `components/Chat/` — ChatContainer, MessageList, MessageRenderer, InputArea
- `components/Sidebar/` — session list with context-menu
- `components/Settings/` — SettingsPage (tabs: profile, user management, DMS folders)
- `hooks/useChatSessions.ts` — SSE stream handling, tool-status events, thinking tokens
- `services/api.js` — streaming chat API; `services/auth.js` — auth (JWT in localStorage)
- `services/dms.ts` — DMS folder CRUD

### PostgreSQL schema (`alice`)

All tables live in the `alice` schema. Schema source: `sql/init-schema.sql`.

Key tables:
- `alice.users` — users with role (`admin`/`haushalt`/`guest`), bcrypt password, must_change_password
- `alice.permissions_home_assistant` — per-domain HA permissions with optional area/entity/time filters
- Documents, images, mails (all mailboxes): readable by role only — `admin` and `haushalt` yes, `guest` no (PROJ-121, no per-doc-type or per-mailbox tables)
- `alice.permissions_system` / `alice.permissions_assistant` — system and chat feature permissions
- `alice.role_templates` — seeded permission templates; applied via `alice.init_user_permissions(user_id, role)`
- `alice.messages` / `alice.sessions` / `alice.user_profiles` — agent memory
- `alice.auth_sessions` / `alice.webauthn_challenges` — authentication
- `alice.dms_watched_folders` — NAS folders watched by DMS scanner (with sort_order)
- `alice.ha_entities` / `alice.ha_intent_templates` / `alice.ha_sync_log` — HA sync state

Permission check function: `alice.check_ha_permission()`.

### Key Environment Variables

| Variable              | Used by            | Purpose                               |
| --------------------- | ------------------ | ------------------------------------- |
| `HA_URL`              | n8n, alice-ha-sync | Home Assistant base URL               |
| `HA_TOKEN`            | n8n, alice-ha-sync | Long-lived HA access token            |
| `OLLAMA_URL`          | alice-agent  | Ollama inference endpoint             |
| `WEAVIATE_URL`        | n8n, alice-ha-sync | Weaviate HTTP endpoint                |
| `POSTGRES_CONNECTION` | n8n                | PostgreSQL connection string          |
| `REDIS_URL`           | n8n                | Redis connection URL                  |
| `MQTT_URL`            | n8n, extractors    | MQTT broker URL                       |
| `JWT_PUBLIC_KEY_PATH` | alice-agent  | RS256 public key for JWT verification |

Full variable list: see `.env.n8n.example` and each container's `.env` file.

### nginx routing

Config lives in `docker/compose/infra/nginx/`. Key proxy rules:
- `/api/stream/` → `alice-agent:8003` (SSE: buffering off, `proxy_read_timeout 300s`)
- `/api/webhook/` → `n8n:5678` (300s timeout)
- `/api/auth/` → `alice-auth:8001`
- Static files served from `nginx/html/alice/`

---

## Feature Tracking

All features are tracked in `features/INDEX.md`. Read it before starting any new feature. Each feature gets its own folder `features/PROJ-X-feature-name/` with `spec.md`, `design.md` and `qa-report.md` (Software Factory layout). Use `/write-spec` to create new specs, `/to-factory PROJ-X` to hand them to the Software Factory. Features up to PROJ-114 are kept as history in `features/old/` (flat files).

---

## Workflow Skills

Features are built by the Software Factory (see `docs/stack.md` and `.claude/rules/general.md`). Locally:
- `/init` — plan a new phase or a larger extension from `docs/briefing.md` + interview (new PRD + feature map; archives the previous PRD and the briefing)
- `/write-spec` — write a feature spec (`features/PROJ-X-<name>/spec.md`)
- `/refine PROJ-X` — change an existing spec
- `/to-factory PROJ-X` — hand the spec to the Software Factory (personal skill from the software-factory repo)
- `/deploy PROJ-X` — deploy a merged feature (the human always deploys)
