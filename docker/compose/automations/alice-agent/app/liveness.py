"""PROJ-156: signs of life in the chat stream.

While a request runs and nothing else is sent (the LLM reads a large prompt, a tool runs, the call waits in the
LLM gateway), a keep-alive goes out every STREAM_HEARTBEAT_SECONDS. It is an SSE comment line (`: keepalive`):
SSE parsers skip it, `data:` readers never see it, so the data the clients evaluate stay unchanged.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any, AsyncIterator

HEARTBEAT_SECONDS = float(os.environ.get("STREAM_HEARTBEAT_SECONDS", "5"))
HEARTBEAT_LINE = b": keepalive\n\n"

_END = object()


async def _next(it: Any) -> Any:
    try:
        return await it.__anext__()
    except StopAsyncIteration:
        return _END


async def with_heartbeat(source: AsyncIterator[Any], interval: float | None = None) -> AsyncIterator[Any]:
    """Yields the items of `source`; yields `None` whenever `interval` seconds passed since the last yield and
    the source has nothing new. No task outlives the iteration: on end, error or cancel the pending step is
    cancelled and the source closed. `interval <= 0` passes the source through unchanged."""
    interval = HEARTBEAT_SECONDS if interval is None else interval
    it = source.__aiter__()
    task: asyncio.Future | None = None
    try:
        while True:
            if interval <= 0:
                item = await _next(it)
            else:
                task = asyncio.ensure_future(_next(it))
                while True:
                    done, _ = await asyncio.wait({task}, timeout=interval)
                    if done:
                        break
                    yield None
                item = task.result()
                task = None
            if item is _END:
                return
            yield item
    finally:
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except BaseException:
                pass
        aclose = getattr(it, "aclose", None)
        if aclose is not None:
            await aclose()
