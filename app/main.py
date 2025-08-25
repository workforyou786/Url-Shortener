from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import select, update, delete
from datetime import timedelta
import asyncio

from .database import Base, engine, SessionLocal
from .models import URL
from .schemas import ShortenRequest, ShortenResponse, URLInfo
from .utils import to_base62, now_utc, is_expired
from .config import BASE_URL, REDIS_URL, RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SEC

# Optional Redis (cache & rate limit). If not available, app still works.
redis = None
if REDIS_URL:
    try:
        import redis as redis_lib
        redis = redis_lib.Redis.from_url(REDIS_URL, decode_responses=True)
        redis.ping()
    except Exception as e:
        redis = None

app = FastAPI(title="URL Shortener", version="1.0.0")

# Create tables
Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def rate_limit(request: Request):
    # Basic sliding window rate limit using Redis. Fallback: in-memory dict (per-process).
    ip = request.client.host if request.client else "unknown"
    key = f"rl:{ip}"
    if redis:
        try:
            with redis.pipeline() as p:
                p.incr(key, 1)
                p.expire(key, RATE_LIMIT_WINDOW_SEC)
                count, _ = p.execute()
            if int(count) > RATE_LIMIT_REQUESTS:
                raise HTTPException(status_code=429, detail="Too many requests")
        except Exception:
            pass  # if redis hiccups, don't block
    else:
        # weak fallback (per-process, not shared)
        if not hasattr(app.state, "rl_map"):
            app.state.rl_map = {}
        rec = app.state.rl_map.get(ip, (0, now_utc()))
        count, start = rec
        if (now_utc() - start).total_seconds() > RATE_LIMIT_WINDOW_SEC:
            count, start = 0, now_utc()
        count += 1
        app.state.rl_map[ip] = (count, start)
        if count > RATE_LIMIT_REQUESTS:
            raise HTTPException(status_code=429, detail="Too many requests")

@app.post("/api/v1/shorten", response_model=ShortenResponse, status_code=201)
async def shorten(payload: ShortenRequest, request: Request, db: Session = Depends(get_db)):
    await rate_limit(request)

    # Optional custom alias
    code = None
    if payload.custom_alias:
        code = payload.custom_alias
        exists = db.scalar(select(URL).where(URL.short_code == code))
        if exists:
            raise HTTPException(status_code=409, detail="Custom alias already in use")

    # Insert a placeholder row to get an autoincrement id when alias not provided
    if not code:
        # Temporary placeholder code; will set real code after we get the id
        placeholder = "pending"
        url = URL(short_code=placeholder, long_url=str(payload.long_url))
        db.add(url)
        db.commit()
        db.refresh(url)
        code = to_base62(url.id)

        # Update with final code
        url.short_code = code
        if payload.ttl_seconds:
            url.expires_at = now_utc() + timedelta(seconds=payload.ttl_seconds)
        db.add(url)
        db.commit()
    else:
        url = URL(short_code=code, long_url=str(payload.long_url))
        if payload.ttl_seconds:
            url.expires_at = now_utc() + timedelta(seconds=payload.ttl_seconds)
        db.add(url)
        db.commit()
        db.refresh(url)

    # Cache
    if redis:
        try:
            ttl = payload.ttl_seconds if payload.ttl_seconds else 0
            key = f"c:{code}"
            if ttl > 0:
                redis.setex(key, ttl, url.long_url)
            else:
                redis.set(key, url.long_url)
        except Exception:
            pass

    short_url = f"{BASE_URL.rstrip('/')}/{code}"
    return ShortenResponse(code=code, short_url=short_url)

@app.get("/{code}")
async def resolve(code: str, request: Request, db: Session = Depends(get_db)):
    await rate_limit(request)

    # Try cache first
    target = None
    if redis:
        try:
            target = redis.get(f"c:{code}")
        except Exception:
            target = None

    if not target:
        url_obj = db.scalar(select(URL).where(URL.short_code == code))
        if not url_obj:
            raise HTTPException(status_code=404, detail="Not found")
        if is_expired(url_obj.expires_at):
            # Optionally delete expired
            db.execute(delete(URL).where(URL.id == url_obj.id))
            db.commit()
            if redis:
                try:
                    redis.delete(f"c:{code}")
                except Exception:
                    pass
            raise HTTPException(status_code=410, detail="Link expired")
        target = url_obj.long_url

        # Backfill cache with remaining TTL if any
        if redis:
            try:
                if url_obj.expires_at:
                    ttl = int((url_obj.expires_at - now_utc()).total_seconds())
                    if ttl > 0:
                        redis.setex(f"c:{code}", ttl, target)
                else:
                    redis.set(f"c:{code}", target)
            except Exception:
                pass

        # Update counters
        url_obj.click_count += 1
        url_obj.last_accessed_at = now_utc()
        db.add(url_obj)
        db.commit()

    # Redirect
    return RedirectResponse(url=target, status_code=307)

@app.get("/api/v1/info/{code}", response_model=URLInfo)
async def info(code: str, db: Session = Depends(get_db)):
    url_obj = db.scalar(select(URL).where(URL.short_code == code))
    if not url_obj:
        raise HTTPException(status_code=404, detail="Not found")
    if is_expired(url_obj.expires_at):
        raise HTTPException(status_code=410, detail="Link expired")
    return URLInfo(
        code=url_obj.short_code,
        long_url=url_obj.long_url,
        created_at=url_obj.created_at,
        expires_at=url_obj.expires_at,
        click_count=url_obj.click_count,
        last_accessed_at=url_obj.last_accessed_at,
    )

@app.delete("/api/v1/{code}", status_code=204)
async def delete_code(code: str, db: Session = Depends(get_db)):
    url_obj = db.scalar(select(URL).where(URL.short_code == code))
    if not url_obj:
        raise HTTPException(status_code=404, detail="Not found")
    db.execute(delete(URL).where(URL.id == url_obj.id))
    db.commit()
    if redis:
        try:
            redis.delete(f"c:{code}")
        except Exception:
            pass
    return Response(status_code=204)

@app.get("/healthz")
async def healthz():
    return {"status": "ok", "redis": bool(redis)}
