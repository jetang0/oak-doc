import asyncio
import os
import pathlib

import asyncpg
from dotenv import load_dotenv

# .env is in the repo root, one level above /db
load_dotenv(pathlib.Path(__file__).resolve().parent.parent / ".env")


async def main():
    conn = await asyncpg.connect(
        os.environ["ADMIN_DATABASE_URL"], statement_cache_size=0
    )
    await conn.execute(
        "create table if not exists schema_migrations "
        "(name text primary key, applied_at timestamptz default now())"
    )
    done = {r["name"] for r in await conn.fetch("select name from schema_migrations")}
    for f in sorted(pathlib.Path(__file__).parent.glob("0*.sql")):
        if f.name in done:
            continue
        print("applying", f.name)
        async with conn.transaction():
            await conn.execute(f.read_text(encoding="utf-8"))
            await conn.execute(
                "insert into schema_migrations (name) values ($1)", f.name
            )
    await conn.close()
    print("done")


asyncio.run(main())