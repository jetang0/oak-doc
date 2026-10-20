import asyncio
import os

import asyncpg
import pytest
from dotenv import load_dotenv

load_dotenv()


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


async def _conn():
    return await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)


def test_public_view_has_no_token_hash():
    async def go():
        conn = await _conn()
        cols = await conn.fetch(
            "select column_name from information_schema.columns "
            "where table_name = 'public_comments'"
        )
        await conn.close()
        return {r["column_name"] for r in cols}

    columns = run(go())
    assert columns, "public_comments view not found"
    assert "token_hash" not in columns


def test_owner_role_cannot_read_abuse_events():
    async def go():
        conn = await _conn()
        try:
            async with conn.transaction():
                await conn.execute("set local role owner_role")
                await conn.fetch("select * from abuse_events")
        finally:
            await conn.close()

    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        run(go())