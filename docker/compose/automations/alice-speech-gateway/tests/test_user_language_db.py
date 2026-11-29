"""
PROJ-144: profile language lookup against the throwaway Postgres
(alice.user_profiles). Skipped without TEST_POSTGRES_DSN.
"""
import json
import os
import uuid

import pytest

from app import speaker_db

DSN = os.environ.get("TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_POSTGRES_DSN not set")


@pytest.fixture
async def pool():
    await speaker_db.init_pool(DSN)
    yield speaker_db._pool
    await speaker_db._pool.close()
    speaker_db._pool = None


async def test_get_language_reads_profile_preference(pool):
    uid_en, uid_empty = str(uuid.uuid4()), str(uuid.uuid4())
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO alice.user_profiles (user_id, preferences) VALUES ($1, $2::jsonb), ($3, '{}'::jsonb)",
            uid_en, json.dumps({"anrede": "du", "sprache": "en"}), uid_empty,
        )
    try:
        assert await speaker_db.get_language(uid_en) == "en"
        assert await speaker_db.get_language(uid_empty) is None
        assert await speaker_db.get_language(str(uuid.uuid4())) is None
        # Non-UUID ids (e.g. "guest") must not raise
        assert await speaker_db.get_language("guest") is None
    finally:
        async with pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM alice.user_profiles WHERE user_id = ANY($1::varchar[])", [uid_en, uid_empty]
            )
