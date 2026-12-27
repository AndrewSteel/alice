---
paths:
  - "frontend/src/app/api/**"
  - "docker/compose/**"
  - "scripts/**"
---

# Backend Development Rules

## Docker Container

- Each container lives in 'docker/compose/{component}/{dockername}/' (compose.yml, Dockerfile, .env.example, code, tests)
- Pick the component by the service's role (table in CLAUDE.md, section Docker): 'etl' (pipeline stages), 'communication' (voice/WebApp access), 'agent', 'tools' (tool services called by the agent or by other services), 'mcps' (MCP servers), 'ai' / 'infra' / 'data' (platform). New services never go to 'automations' (n8n and legacy only). A WebApp API goes to the component of the domain it serves (pipeline settings such as watched folders or mailboxes → 'etl', chat sessions → 'communication'), not to 'tools'
- All files belonging to the container are located in the same directory as the Dockerfile
- Expand 'STACKS' in 'docker/compose/scripts/Makefile' to add new containers
- Use 'docker/compose/scripts/Makefile' for common commands (build, up, down, logs)
- Use 'scripts/sync-compose.sh' to sync compose files to project root

## Database (postgresql)

- ALWAYS enable Row Level Security on every table
- Create RLS policies for SELECT, INSERT, UPDATE, DELETE
- Add indexes on columns used in WHERE, ORDER BY, and JOIN clauses
- Use foreign keys with ON DELETE CASCADE where appropriate
- Never skip RLS - security first

## API Routes

- Validate all inputs using Zod schemas before processing
- Always check authentication: verify user session exists
- Return meaningful error messages with appropriate HTTP status codes
- Use `.limit()` on all list queries

## Query Patterns

- Use postgresql joins instead of N+1 query loops
- Use `unstable_cache` from Next.js for rarely-changing data
- Always handle errors from postgresql responses

## Security

- Never hardcode secrets in source code
- Use environment variables for all credentials
- Validate and sanitize all user input
- Use parameterized queries (postgresql handles this)
