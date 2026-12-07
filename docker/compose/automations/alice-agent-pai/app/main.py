"""alice-agent-pai — spike prototype on Pydantic AI (PROJ-133). Internal only: POST /ask, GET /health."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import agent
from .config import Settings

logger = logging.getLogger("alice-agent-pai")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.settings = Settings.from_env()
    app.state.client = httpx.AsyncClient()
    app.state.model = None   # tests inject a model
    app.state.clock = None   # tests inject a fixed clock
    yield
    await app.state.client.aclose()


app = FastAPI(title="alice-agent-pai", lifespan=lifespan)


@app.get("/health")
async def health():
    # shallow on purpose: the prototype is started for measurement runs, the LLM may be busy
    return {"status": "healthy"}


@app.post("/ask")
async def ask(body: AskRequest):
    try:
        return await agent.ask(body.question, app.state.settings, app.state.client, app.state.model, app.state.clock)
    except Exception as exc:
        logger.exception("ask failed")
        return JSONResponse(status_code=502, content={"error": "agent_failed", "message": exc.__class__.__name__})
