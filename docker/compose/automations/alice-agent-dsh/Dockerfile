FROM node:24-slim

# Claude Code CLI: the cloud sub-agent is `claude -p` (hybrid scenario). Login of the admin comes as a volume.
RUN npm install -g --no-audit --no-fund @anthropic-ai/claude-code@2.1.336 && npm cache clean --force

WORKDIR /app

# DeepSeek Harness (dsh) and the MCP SDK, exact versions from the lock file
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund
ENV PATH=/app/node_modules/.bin:$PATH

COPY src/ ./src/

# Node runs TypeScript directly (type stripping)
CMD ["node", "src/server.ts"]
