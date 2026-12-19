import hashlib
import hmac
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

import asyncpg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from fastapi import Request
from fastapi.responses import JSONResponse

try:
    from . import db
    from .ratelimit import (
        client_ip,
        env_int,
        ip_hash_secret_is_valid,
        ip_hash,
    )
except ImportError:
    import db
    from ratelimit import (
        client_ip,
        env_int,
        ip_hash_secret_is_valid,
        ip_hash,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    if rate_limit_enabled() and not ip_hash_secret_is_valid():
        logging.getLogger(__name__).warning(
            "IP_HASH_SECRET is missing or too short; public reads remain available, "
            "but rate-limited comment writes will return 503."
        )
    if os.getenv("RATE_LIMIT_ENABLED", "true").lower() not in ("true", "1", "yes"):
        print("WARNING: RATE_LIMIT_ENABLED=false; spam protection is disabled.")
    await db.init_pool()
    yield
    await db.close_pool()


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


class NewComment(BaseModel):
    id: uuid.UUID
    clip_id: str = Field(min_length=1, max_length=50)
    display_name: str = Field(min_length=1, max_length=40)
    body: str = Field(min_length=1, max_length=1000)
    owner_tag: str = Field(pattern=r"^[0-9a-f]{64}$")
    website: str = ""
    elapsed_ms: Optional[int] = None


class DeleteRequest(BaseModel):
    secret: str = Field(pattern=r"^[0-9a-f]{64}$")


def rate_limit_enabled() -> bool:
    return os.getenv("RATE_LIMIT_ENABLED", "true").lower() in ("true", "1", "yes")


def too_many(retry_after: int = 60) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail="Too many requests",
        headers={"Retry-After": str(retry_after)},
    )


def ip_hash_for_request(request: Request) -> Optional[str]:
    raw_ip = client_ip(request)
    if raw_ip is None or not ip_hash_secret_is_valid():
        return None
    secret = os.environ["IP_HASH_SECRET"]
    return ip_hash(secret, datetime.now(timezone.utc).date(), raw_ip)


@app.get("/health")
async def health():
    async with db.pool().acquire() as conn:
        user = await conn.fetchval("select current_user")
    return {"db_user": user}


@app.get("/clips/{clip_id}/comments")
async def list_comments(clip_id: str):
    async with db.pool().acquire() as conn:
        rows = await conn.fetch(
            "select id, display_name, body, created_at, owner_tag from public_comments "
            "where clip_id = $1 order by created_at",
            clip_id,
        )
    return [dict(r) for r in rows]


@app.post("/comments", status_code=201)
async def create_comment(c: NewComment, request: Request):
    if not rate_limit_enabled():
        async with db.pool().acquire() as conn:
            enabled = await conn.fetchval(
                "select value from settings where key = 'comments_enabled'"
            )
            if enabled != "true":
                raise HTTPException(403, "Comments are turned off")
            try:
                async with conn.transaction():
                    row = await conn.fetchrow(
                        "insert into comments (id, clip_id, display_name, body, owner_tag) "
                        "values ($1, $2, $3, $4, $5) returning id, created_at",
                        c.id, c.clip_id, c.display_name, c.body, c.owner_tag,
                    )
            except asyncpg.UniqueViolationError:
                raise HTTPException(409, "Comment already exists") from None
        return {"id": str(row["id"]), "created_at": row["created_at"]}

    async with db.pool().acquire() as conn:
        enabled = await conn.fetchval(
            "select value from settings where key = 'comments_enabled'"
        )
        if enabled != "true":
            raise HTTPException(403, "Comments are turned off")

        hashed_ip = ip_hash_for_request(request)
        if hashed_ip is None:
            raise HTTPException(503, "Service unavailable")

        if c.website:
            try:
                async with conn.transaction():
                    await conn.execute("select pg_advisory_xact_lock(hashtext($1))", hashed_ip)
                    await conn.execute(
                        "insert into abuse_events (ip_hash, kind) values ($1, 'post')",
                        hashed_ip,
                    )
            except Exception:
                raise HTTPException(503, "Service unavailable") from None
            return {
                "id": str(uuid.uuid4()),
                "created_at": datetime.now(timezone.utc),
            }

        if c.elapsed_ms is not None and c.elapsed_ms < 2000:
            try:
                async with conn.transaction():
                    await conn.execute("select pg_advisory_xact_lock(hashtext($1))", hashed_ip)
                    await conn.execute(
                        "insert into abuse_events (ip_hash, kind) values ($1, 'post')",
                        hashed_ip,
                    )
            except Exception:
                raise HTTPException(503, "Service unavailable") from None
            raise too_many()

        try:
            blocked = False
            duplicate = False
            row = None
            async with conn.transaction():
                await conn.execute("select pg_advisory_xact_lock(hashtext($1))", hashed_ip)
                minute_count = await conn.fetchval(
                    "select count(*) from abuse_events "
                    "where ip_hash=$1 and kind='post' and created_at >= now()-interval '60 seconds'",
                    hashed_ip,
                )
                hour_count = await conn.fetchval(
                    "select count(*) from abuse_events "
                    "where ip_hash=$1 and kind='post' and created_at >= now()-interval '3600 seconds'",
                    hashed_ip,
                )
                await conn.execute(
                    "insert into abuse_events (ip_hash, kind) values ($1, 'post')",
                    hashed_ip,
                )
                global_count = await conn.fetchval(
                    "select count(*) from comments "
                    "where created_at >= now()-interval '3600 seconds'"
                )
                post_min = env_int("POST_PER_MIN", 3)
                post_hour = env_int("POST_PER_HOUR", 10)
                global_hour = env_int("GLOBAL_POST_PER_HOUR", 100)

                if minute_count >= post_min or hour_count >= post_hour or global_count >= global_hour:
                    blocked = True
                else:
                    try:
                        async with conn.transaction():
                            row = await conn.fetchrow(
                                "insert into comments (id, clip_id, display_name, body, owner_tag) "
                                "values ($1, $2, $3, $4, $5) returning id, created_at",
                                c.id, c.clip_id, c.display_name, c.body, c.owner_tag,
                            )
                    except asyncpg.UniqueViolationError:
                        duplicate = True
        except Exception:
            raise HTTPException(503, "Service unavailable") from None

        if blocked:
            raise too_many()
        if duplicate:
            raise HTTPException(409, "Comment already exists")
        return {"id": str(row["id"]), "created_at": row["created_at"]}


@app.delete("/comments/{comment_id}", status_code=204)
async def delete_comment(comment_id: str, request: DeleteRequest, http_request: Request):
    try:
        parsed_id = uuid.UUID(comment_id)
    except ValueError:
        raise HTTPException(404, "Not found") from None

    dummy_tag = "0" * 64

    async with db.pool().acquire() as conn:
        if not rate_limit_enabled():
            async with conn.transaction():
                row = await conn.fetchrow(
                    "select owner_tag from comments where id = $1",
                    parsed_id,
                )
                provided_tag = hashlib.sha256(bytes.fromhex(request.secret)).hexdigest()
                stored_tag = row["owner_tag"] if row and row["owner_tag"] else dummy_tag
                matches = hmac.compare_digest(stored_tag, provided_tag)
                if not row or not row["owner_tag"] or not matches:
                    raise HTTPException(404, "Not found")
                result = await conn.execute(
                    "delete from comments where id = $1 and owner_tag = $2",
                    parsed_id, row["owner_tag"],
                )
                if result != "DELETE 1":
                    raise HTTPException(404, "Not found")
            return None

        hashed_ip = ip_hash_for_request(http_request)
        if hashed_ip is None:
            raise HTTPException(503, "Service unavailable")

        blocked = False
        not_found = False
        try:
            async with conn.transaction():
                await conn.execute("select pg_advisory_xact_lock(hashtext($1))", hashed_ip)
                minute_count = await conn.fetchval(
                    "select count(*) from abuse_events "
                    "where ip_hash=$1 and kind='delete' and created_at >= now()-interval '60 seconds'",
                    hashed_ip,
                )
                await conn.execute(
                    "insert into abuse_events (ip_hash, kind) values ($1, 'delete')",
                    hashed_ip,
                )
                delete_per_min = env_int("DELETE_PER_MIN", 10)
                if minute_count >= delete_per_min:
                    blocked = True
                else:
                    row = await conn.fetchrow(
                        "select owner_tag from comments where id = $1",
                        parsed_id,
                    )
                    provided_tag = hashlib.sha256(bytes.fromhex(request.secret)).hexdigest()
                    stored_tag = row["owner_tag"] if row and row["owner_tag"] else dummy_tag
                    matches = hmac.compare_digest(stored_tag, provided_tag)
                    if not row or not row["owner_tag"] or not matches:
                        not_found = True
                    else:
                        result = await conn.execute(
                            "delete from comments where id = $1 and owner_tag = $2",
                            parsed_id, row["owner_tag"],
                        )
                        if result != "DELETE 1":
                            not_found = True
        except Exception:
            raise HTTPException(503, "Service unavailable") from None

        if blocked:
            raise too_many()
        if not_found:
            raise HTTPException(404, "Not found")
        return None
