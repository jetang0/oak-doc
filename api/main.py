import hashlib
import hmac
import uuid
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import db


@asynccontextmanager
async def lifespan(app: FastAPI):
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


class DeleteRequest(BaseModel):
    secret: str = Field(pattern=r"^[0-9a-f]{64}$")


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
async def create_comment(c: NewComment):
    # TODO(M2): rate limit + IP hash -> abuse_events
    async with db.pool().acquire() as conn:
        enabled = await conn.fetchval(
            "select value from settings where key = 'comments_enabled'"
        )
        if enabled != "true":
            raise HTTPException(403, "Comments are turned off")
        try:
            row = await conn.fetchrow(
                "insert into comments (id, clip_id, display_name, body, owner_tag) "
                "values ($1, $2, $3, $4, $5) returning id, created_at",
                c.id, c.clip_id, c.display_name, c.body, c.owner_tag,
            )
        except asyncpg.UniqueViolationError:
            raise HTTPException(409, "Comment already exists") from None
    return {"id": str(row["id"]), "created_at": row["created_at"]}


@app.delete("/comments/{comment_id}", status_code=204)
async def delete_comment(comment_id: str, request: DeleteRequest):
    try:
        parsed_id = uuid.UUID(comment_id)
    except ValueError:
        raise HTTPException(404, "Not found") from None

    dummy_tag = "0" * 64

    async with db.pool().acquire() as conn:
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
