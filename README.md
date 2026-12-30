# ALICE — ArtificiaL Intelligence Communication Engine

A local-first, speech-first personal assistant that unifies smart home control, document management, finances, mail and chat under a single conversational interface. All AI inference runs locally on dedicated hardware — no cloud required.

---

## Development Status

| Phase     | Status     | Description                                                                |
| --------- | ---------- | -------------------------------------------------------------------------- |
| Phase 0   | ✅ Deployed | Hardware setup, GPU configuration, storage layout                          |
| Phase 1   | ✅ Deployed | Core stack: Ollama, Weaviate, PostgreSQL, React PWA                   |
| Phase 1.2 | ✅ Deployed | HA-first intent routing with semantic matching                             |
| Phase 1.5 | ✅ Deployed | JWT authentication, login screen, services sidebar                         |
| Phase 1.6 | ✅ Deployed | DMS pipeline v2, user management, streaming infrastructure, RS256 auth     |
| Phase 2.1 | ✅ Deployed | Speech gateway: Whisper STT + TTS (Piper, since PROJ-144 Phonon), WebApp voice, TTS latency tuning |
| Phase 2.2 | ✅ Deployed | HA Voice Integration, Speaker-ID, ESPHome feedback, chat storage & archive |
| Phase 2.3 | ✅ Deployed | Mail IMAP integration, Vision-Chat Flip-Cards, DMS thumbnail generation    |
| Phase 3   | ⏸ Paused   | DMS quality & coverage (classification/language fixes, completeness dashboard), Timer/Calendar/Tasks/Contacts/Websearch agents, HA variable intents & area context — temporarily closed 2026-11-01 for ETL replanning |
| Phase 4   | 🗓 Planned  | Display routing (PROJ-45), multi-display output, deeper financial analysis (PROJ-59) |

---

## Architecture

```text
CLIENT (React PWA + HA Voice Devices + ESPHome Wyoming Satellites)
    ↓
SPEECH GATEWAY (alice-speech-gateway — Python: Whisper large-v3 STT, TTS via alice-tts (Phonon),
    Wyoming protocol (port 10300) + WebSocket (port 10301), Speaker-ID via embeddings)
    ↓
CHAT SERVICE (alice-agent — Python/FastAPI, SSE streaming)
    ↓
ORCHESTRATION (llama.cpp — Qwen3.8-27B via native tool-use;
    tools run inside alice-agent or as small Python services)
    ↓
DATA (Weaviate, PostgreSQL alice schema, Redis, NAS documents)
```

**Core principle:** One LLM call with native tool-use — no two-step routing. The model directly selects and executes tools: `home_assistant`, `remember`, `recall` and — for the roles `admin`/`haushalt` — the archive tools of `alice-search-tools` (PROJ-128): `search_documents`, `search_emails`, `search_images`, `get_source_details` and the exact structured queries `query_bookings`, `query_statements`, `query_invoices`, `query_contracts`, `query_securities`, `query_documents`.

**Streaming:** `alice-agent` streams LLM tokens to the browser via Server-Sent Events. Tool status events, reasoning tokens, and `vision_results` events (for Flip-Card display) are pushed inline.

**Authentication:** JWTs are issued by `alice-auth` using RS256. The private key stays in alice-auth; other services verify tokens with the public key only — no shared secret crosses container boundaries.

---

## Key Design Principles

**AI-First** — The LLM is the decision-maker; all other systems (Home Assistant, Weaviate, Postgres) are tools it calls.

**Speech-First** — Voice is the primary interaction channel. Wakeword-activated ESPHome satellites and HA Voice devices connect via Wyoming protocol; browser push-to-talk uses WebSocket — both route through the same central pipeline.

**Local-First** — Accessible only via VPN. All inference (LLM, STT, TTS, embeddings) runs on local hardware.

**Graceful Degradation** — If a component fails, the system falls back to simpler behavior rather than failing entirely.

---

## Infrastructure

### Hardware

| Component                                             | Role                                       |
| ----------------------------------------------------- | ------------------------------------------ |
| Headless server (Ryzen 9 + RTX 3090 + TITAN X Pascal) | AI core, Docker stack                      |
| Proxmox server                                        | Home Assistant, Pi-hole, InfluxDB, Grafana |
| Synology NAS                                          | Document storage, backups, warm storage    |

### GPU Allocation

| Container                     | GPU      | VRAM    | Purpose                                |
| ----------------------------- | -------- | ------- | -------------------------------------- |
| llama-3090 (llama.cpp router) | RTX 3090 | ~19.5 GB | Qwen3.8-27B Q4_K_M + F16 mmproj (chat/vision, id `qwen3.8-27b`, ctx 32768, parallel 1) OR Mistral-Small-3.2-24B Q4_K_M ~14 GB (DMS, id `mistral-small-3.2-24b`) — one model resident at a time |
| weaviate-transformers         | RTX 3090 | ~0.8 GB | text2vec embeddings (MiniLM-L12-v2); CUDA allocator capped (`PYTORCH_CUDA_ALLOC_CONF`) — was ~3.3 GB |
| weaviate-multi2vec            | RTX 3090 | ~1.4 GB | CLIP image+text embeddings (kept on GPU)|
| wyoming-whisper               | TITAN X  | shared  | Whisper large-v3 STT                   |
| ollama-titan                  | TITAN X  | shared  | Ollama for Jupyter / GPU experiments (not in the Alice request path) |

The RTX 3090's 24 GB is shared: qwen (~20.9 GB) + the two Weaviate inference
containers (~2.2 GB) sit at ~23.1 / 24 GB, ~1.5 GB free. `parallel = 1` (one KV
slot) and the allocator cap on `weaviate-transformers` are what make it fit;
`ctx-size 16384` is the agent-tool-loop minimum. If qwen OOMs under load, drop
`ctx-size` to 12288 or move `weaviate-transformers` to CPU. Details:
`docker/compose/ai/llama-3090/README.md`.

### Storage

| Tier                | Mount       | Contents                                                    |
| ------------------- | ----------- | ----------------------------------------------------------- |
| Hot (980 Pro NVMe)  | `/srv/hot`  | AI models, Weaviate index, Whisper models, embedding caches |
| Warm (ZFS mirror)   | `/srv/warm` | PostgreSQL, DMS thumbnails, persistent data       |
| Cold (Synology NAS) | `/mnt/nas`  | Source documents, mail attachments, backups                 |

### Docker Services

| Service                 | Purpose                                                                                     |
| ----------------------- | ------------------------------------------------------------------------------------------- |
| `alice-agent`     | Primary chat endpoint: FastAPI/SSE streaming, JWT RS256 verification, vision_results events; declarative tool registry, MCP servers by configuration, home_assistant tool in Python (PROJ-134) |
| `alice-search-tools`    | Archive tools (PROJ-128, read-only): document/mail/image search over the RAG index, details by source id, exact structured queries on PostgreSQL, thumbnails by source id (`GET /api/search/thumbnail/{id}`, JWT + role admin/haushalt) |
| `alice-agent-eval`      | Measurement script and question-catalog format (PROJ-133): scores `alice-agent` rule-based |
| `alice-auth`            | JWT issuance (RS256), bcrypt password verification, OTP email                               |
| `alice-speech-gateway`  | Wyoming + WebSocket speech bridge: Whisper STT, TTS via alice-tts, Speaker-ID embedding     |
| `alice-ha-sync`         | HA entity sync: conversation-filter, area registry, value placeholder expansion             |
| `alice-mailbox-api`     | Mailbox management of the WebApp (PROJ-140): `/api/mail/mailboxes`, connection test before saving;  |
| `wyoming-whisper`       | Whisper large-v3 STT (Wyoming protocol, port 10300)                                         |
| `alice-tts`             | Phonon 40m Multilingual TTS on the CPU (Wyoming protocol, port 10200); voice per language   |
| `llama-3090`            | llama.cpp router (RTX 3090) — the single inference endpoint for chat, DMS and vision; dynamically loads Qwen3.8-27B (id `qwen3.8-27b`) / Mistral-Small-3.2-24B (id `mistral-small-3.2-24b`), one resident, no idle-unload; External: `llama3090.happy-mining.de` (old `ollama3090…` → 301). |
| `alice-llm-gateway`     | Priority gateway in front of `llama-3090` (PROJ-111): the only route to the GPU; hands the single slot to interactive callers (chat, OpenWebUI, external vhost) before background ones (ETL services). Per-caller keys, Prometheus job `llm-gateway` |
| `ollama-titan`          | Ollama on the TITAN X — Jupyter / GPU experiments only, not in the Alice request path       |
| `weaviate`              | Vector search                                                                               |
| `weaviate-transformers` | text2vec-transformers inference (RTX 3090)                                                  |
| `weaviate-multi2vec`    | CLIP multimodal embeddings (RTX 3090)                                                       |
| `postgres`              | Structured data: alice schema, auth sessions, messages, user profiles                       |
| `redis`                 | DMS state (hash index, queued files), session cache                                         |
| `mqtt`                  | Event bus (alice/# topics) — DMS pipeline, thumbnail triggers, HA sync                      |
| `nginx`                 | Reverse proxy, React static files, SSE proxy (buffering disabled)                           |

---

## Memory Architecture (Three Tiers)

| Tier      | Store                            | Scope            | Contents                                |
| --------- | -------------------------------- | ---------------- | --------------------------------------- |
| Working   | PostgreSQL `alice.messages`      | Last 20 messages | Active session context                  |
| Long-term | Weaviate `AliceMemory`           | Permanent        | Semantic search over past conversations |
| Profile   | PostgreSQL `alice.user_profiles` | Permanent        | User facts, preferences                 |

Chat sessions are stored for 30 days with auto-generated titles. Admins can browse all user sessions via the Settings → Chat Archive tab.

The system prompt (`memory.build_system_prompt`) always includes the current date, weekday, and time (Europe/Berlin), so the LLM doesn't have to guess it for time-based queries.

---

## ETL Pipeline

Documents, mails and images flow through small Python services (`docker/compose/etl/`), coordinated by the source registry (`alice-source-registry`):

```text
NAS folders (admin UI: alice-dms-folder-api) + mailboxes (alice-mailbox-api → alice-mail-import)
    ↓ alice-file-detection: new / duplicate / moved / changed
    ↓ alice-text-extraction, alice-image-processing, alice-thumbnails
    ↓ alice-document-classify (LLM via alice-llm-gateway) → alice-document-database (PostgreSQL)
    ↓ alice-rag-index (Weaviate), alice-wiki-ingest (Markdown wiki)
```

Status of the pipeline: `alice-etl-status` (WebApp view), rebuilds: `alice-etl-rebuild`. Thumbnails are served by `alice-search-tools` (`GET /api/search/thumbnail/{source id}`).

---

## Vision-Chat (Flip-Cards)

When a DMS search returns multiple results, `alice-agent` emits a `vision_results` SSE event alongside the normal text stream. The React frontend displays results as interactive **Flip-Cards** in a split-screen layout:

| Mode        | Vision panel | Text panel | Desktop layout      |
| ----------- | ------------ | ---------- | ------------------- |
| Text only   | hidden       | full width | default after login |
| Vision only | full width   | hidden     | after visual query  |
| Split       | 2/3 width    | 1/3 width  | user-toggled        |

Each card has three faces: **Front** (thumbnail + metadata), **Back** (Weaviate schema fields), **Summary** (AI-generated summary). On mobile, swipe left/right switches between panels; portrait shows 2 cards/row, landscape 4 cards/row.

---

## Speech Pipeline

```text
ESPHome satellite / HA Voice device
    → Wyoming protocol (port 10300)
    → alice-speech-gateway
    → Whisper large-v3 STT (German, TITAN X)
    → alice-agent (HTTP POST)
    → LLM response
    → alice-tts: Phonon 40m Multilingual TTS (CPU), voice by the user's language
    → Wyoming audio back to device

Browser push-to-talk
    → WebSocket (port 10301, /api/speech/)
    → alice-speech-gateway (same pipeline)
    → TTS audio stream back to browser
```

Speaker recognition identifies the active user from voice embeddings stored in PostgreSQL; the resolved user identity is passed to alice-agent as the authenticated user context.

---

## Domain Coverage

| Domain          | Status     | Capability                                                                                             |
| --------------- | ---------- | ------------------------------------------------------------------------------------------------------ |
| Smart Home      | ✅ Deployed | Lights, climate, covers, locks, media players, switches, vacuum — conversation-exposed entities only   |
| Documents (DMS) | ✅ Deployed | Invoices, bank statements (+ per-transaction search), contracts, emails, securities; Flip-Card view    |
| Mail            | ✅ Deployed | IMAP import (ETL); search and retrieve mails via natural language                                   |
| Memory          | ✅ Deployed | Persistent facts, 30-day conversation history, user preferences                                        |
| User Management | ✅ Deployed | Admin: create/deactivate/delete users, OTP reset, chat archive; self-service: password, email, profile |
| Voice           | ✅ Deployed | ESPHome Wyoming satellites, HA Voice devices, browser push-to-talk, Speaker-ID                         |
| Finances        | ✅ Deployed | Bank transaction search; deeper analysis planned for Phase 4                                           |
| Display Routing | 🗓 Planned  | Config table (wallpanel/TV/PC), router per display target (PROJ-45)                                |

---

## Latency Targets

| Scenario                    | Target         | Maximum        |
| --------------------------- | -------------- | -------------- |
| LLM first token (streaming) | < 800 ms       | 1,500 ms       |
| LLM full response           | < 2,000 ms     | 4,000 ms       |
| HA tool execution           | < 300 ms       | 500 ms         |
| **End-to-end (text)**       | **< 3,000 ms** | **< 5,000 ms** |
| End-to-end (voice)          | < 2,000 ms     | 3,500 ms       |
| TTS first audio chunk       | < 3,000 ms     | 5,000 ms       |

---

## Repository Structure

```text
alice/
├── docker/compose/          # Docker Compose files per service category
│   ├── ai/                  # llama-3090 (llama.cpp), Ollama (Jupyter), Whisper, OpenWebUI, alice-llm-gateway
│   ├── infra/               # nginx, Prometheus, Grafana, MQTT
│   ├── data/                # PostgreSQL, Redis, Weaviate
│   ├── etl/                 # ETL pipeline (source registry → extraction → classification → RAG/wiki), alice-ha-sync, alice-dms-folder-api, alice-mailbox-api
│   ├── communication/       # alice-speech-gateway, alice-tts, hassil-parser, alice-auth, alice-wiki-view, alice-session-api
│   ├── agent/               # alice-agent, alice-agent-eval
│   ├── tools/               # tools for the agent and other services: alice-calendar, alice-lists, alice-search-tools, alice-google-connect, alice-quote-service
│   ├── mcps/                # ha-mcp
│   └── nas-volumes.yml      # shared NAS mounts (from nas-volumes.example.yml)
├── features/                # INDEX.md + one folder per feature (spec.md, design.md, qa-report.md); old/ = history up to PROJ-114
├── frontend/                # React + TypeScript + Tailwind PWA
│   └── src/components/
│       ├── Vision/          # FlipCard, VisionPanel, ThumbnailImage, FlipCardGrid
│       ├── Chat/            # ChatWindow, MessageList, InputArea
│       ├── Sidebar/         # Session list
│       └── Settings/        # Profile, user management, DMS folders, chat archive
├── schemas/                 # Weaviate collection schemas (JSON)
├── scripts/                 # Setup and operational scripts
│   ├── setup-database.sh         # Create DB + apply init-schema.sql
│   ├── set-initial-passwords.sh  # Interactive bcrypt password setup
│   ├── init-weaviate-schema.sh   # Initialize Weaviate collections (DocumentChunk, EmailChunk, ImageChunk, HAIntent, AliceMemory)
│   ├── cleanup-legacy-data.py    # One-time backup + dry-run/delete of the old system's data (PROJ-182)
│   ├── seed-timer-intents.sh     # Seed timer intents into Weaviate
│   ├── deploy-frontend.sh        # Build + copy to nginx html/
│   └── sync-compose.example.sh   # Template for sync-compose.sh (set your host)
├── sql/
│   ├── init-schema.sql           # Consolidated schema
│   └── seed-users.example.sql    # Template for initial users
```

---

## Quick Start (Development)

```bash
# 1. List your NAS shares (each service has its own .env.example)
cp docker/compose/nas-volumes.example.yml docker/compose/nas-volumes.yml

# 2. Apply PostgreSQL schema
docker exec -i postgres psql -U user -d alice < sql/init-schema.sql

# 3. Seed users (copy example, fill in real names/emails)
cp sql/seed-users.example.sql sql/seed-users.sql
# edit sql/seed-users.sql, then:
docker exec -i postgres psql -U user -d alice < sql/seed-users.sql

# 4. Set initial passwords interactively
./scripts/set-initial-passwords.sh

# 5. Initialize Weaviate collections
./scripts/init-weaviate-schema.sh http://weaviate:8080

# 6. Seed timer intents into Weaviate
./scripts/seed-timer-intents.sh

# 7. Start frontend dev server
cd frontend && npm ci && npm run dev
```

See `CLAUDE.md` for full development reference and AI assistant instructions.

---

## Deployment

```bash
# Sync compose files to production server (first time: copy the template, set your host)
cp scripts/sync-compose.example.sh scripts/sync-compose.sh
./scripts/sync-compose.sh

# Reload nginx after config changes
ssh user@your-server "docker exec nginx nginx -s reload"

# Deploy frontend
./scripts/deploy-frontend.sh   # builds + copies to nginx html/
./scripts/sync-compose.sh      # syncs to server (both steps required)

# Rebuild a container after code changes (example)
ssh user@your-server "docker compose -f /srv/compose/agent/alice-agent/compose.yml up -d --build --force-recreate"
```

Access is restricted to VPN.

---

## Acknowledgements

The development workflow for this project is based on the **[AI Coding Starter Kit](https://github.com/AlexPEClub/ai-coding-starter-kit)** by **Alex Sprogis**, adapted with modifications for this project.

Created by **Alex Sprogis** – AI Product Engineer & Content Creator.

- [YouTube](https://www.youtube.com/@alex.sprogis)
- [Website](https://alexsprogis.de)
