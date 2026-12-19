# oak-doc

An account-free short-video comment app with seed-derived comment ownership, built with React, FastAPI, and PostgreSQL.

## Run locally

Create a root `.env` from `.env.example` and configure the database URLs. `IP_HASH_SECRET` is the server-side salt for rate-limit IP hashes: public reads work without it, but rate-limited comment writes require a value of at least 32 characters. Set `VITE_API_URL` in `web/.env` or the environment where Vite starts.

In one terminal, install the API dependencies and start the API:

```sh
python -m pip install -r api/requirements.txt
cd api
uvicorn main:app --no-access-log --no-proxy-headers
```

In a second terminal, start the web app:

```sh
cd web
npm ci
npm run dev
```

## Tests

With the database configured in `.env`, run from the repository root:

```sh
python -m pytest tests
```

The database policy tests require `DATABASE_URL` and `ADMIN_DATABASE_URL`.

## Role architecture

<!-- Add the role architecture diagram here. -->

## Seed/capability architecture

<!-- Add the seed/capability architecture diagram here. -->
