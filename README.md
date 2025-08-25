# URL Shortener – System Design + Working Project (FastAPI)

This repo contains a **production-leaning** URL shortener implemented in **FastAPI** with **SQLite** (dev) and optional **Redis** for caching/rate‑limiting. It comes with a **Dockerfile** and **docker-compose** to spin up the service locally (including Redis).

## 🎯 Goals (Functional & Non‑Functional)
**Functional**
- Shorten a long URL (`POST /api/v1/shorten`), optional custom alias and TTL.
- Resolve and redirect (`GET /{code}`).
- Retrieve metadata (`GET /api/v1/info/{code}`).
- Optional delete (`DELETE /api/v1/{code}`).

**Non‑Functional**
- Low latency reads (hot-path cached in Redis).
- High write success (id→base62 avoids collisions).
- Rate limiting per IP to prevent abuse.
- Observability-ready (structured logs, simple health check).

## 🏗️ High-Level Architecture
```
Client ──► API Gateway/Load Balancer ──► FastAPI app (ASGI/Uvicorn)
                                   ├─► Redis (cache: code→URL, rate limiting)
                                   └─► SQL DB (URLs, metadata)
```

- **Write path**: insert row → get auto-increment ID → encode base62 as `code` → update row with `code` → cache (`code → long_url`) → return short URL.
- **Read path**: check Redis cache; on hit, redirect immediately; on miss, read DB, backfill cache, then redirect.
- **Custom aliases**: validated and stored directly in `short_code` with uniqueness enforced.
- **TTL/Expiry**: optional; expired codes return `410 Gone` and are purged from cache.

## 🗃️ Data Model (SQL)
**urls**
- `id` (PK, integer, autoincrement)
- `short_code` (varchar, unique, indexed)
- `long_url` (text, indexed prefix)
- `created_at` (datetime, UTC)
- `expires_at` (nullable datetime, UTC)
- `click_count` (int, default 0)
- `last_accessed_at` (nullable datetime)

**Indexes**
- `idx_urls_short_code` unique
- optionally partial index on `expires_at` for cleanup jobs

## 🔌 API Spec
- `POST /api/v1/shorten`
  - Body: `{ "long_url": "https://…", "custom_alias": "my-link", "ttl_seconds": 3600 }`
  - 201: `{ "code": "abc123", "short_url": "https://<BASE_URL>/abc123" }`
  - 409 if alias taken, 400 invalid URL.
- `GET /{code}` → `307 Temporary Redirect` to the long URL (or `404/410`).
- `GET /api/v1/info/{code}` → metadata (including clicks, expiry).
- `DELETE /api/v1/{code}` → 204 (soft delete not implemented; for demo we hard delete).

## 📈 Scaling Strategy
- **Cache-first reads**; Redis cluster/sharding as traffic grows.
- **DB**: start with single SQL instance; evolve to read replicas; eventually move to NoSQL for hot key counters and keep SQL for canonical data.
- **ID Generation**: base62 of autoincrement works for a single writer; for multi-writer, switch to **Snowflake**-style IDs or **ULIDs**, then base62 encode.
- **Partitioning**: shard by `short_code` prefix to spread load.
- **CDN**: terminate at CDN/edge with edge KV cache of `code → URL` for extremely hot links.
- **Background Workers**: for expiry cleanup, analytics, and async logging.

## 🧪 Local Run (no Docker)
```bash
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
# Open: http://127.0.0.1:8000/docs
```

## 🐳 Run with Docker
```bash
docker compose up --build
# App: http://127.0.0.1:8000
# Swagger UI: http://127.0.0.1:8000/docs
```

## ⚙️ Environment
Copy `.env.example` to `.env` and adjust as needed.
- `BASE_URL=http://127.0.0.1:8000`
- `DATABASE_URL=sqlite:///./url_shortener.db`
- `REDIS_URL=redis://redis:6379/0`

## 🧭 Notes
- This demo sets secure defaults (basic validation, rate limit), but **do not** expose as-is to the public internet without hardening (auth, WAF, observability, backups).
- For learning purposes only.
# Url-Shortener
