import hashlib
import secrets
from contextlib import asynccontextmanager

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
    allow_origins=["http://localhost:5173"],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


class NewComment(BaseModel):
    clip_id: str = Field(min_length=1, max_length=50)
    display_name: str = Field(min_length=1, max_length=40)
    body: str = Field(min_length=1, max_length=1000)


@app.get("/health")
async def health():
    async with db.pool().acquire() as conn:
        user = await conn.fetchval("select current_user")
    return {"db_user": user}


@app.get("/clips/{clip_id}/comments")
async def list_comments(clip_id: str):
    async with db.pool().acquire() as conn:
        rows = await conn.fetch(
            "select id, display_name, body, created_at from public_comments "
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
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = await conn.fetchrow(
            "insert into comments (clip_id, display_name, body, token_hash) "
            "values ($1, $2, $3, $4) returning id, created_at",
            c.clip_id, c.display_name, c.body, token_hash,
        )
    return {"id": str(row["id"]), "created_at": row["created_at"], "token": token}