"""YTVidSave - FastAPI application (public deployment edition).

Security & multi-tenant notes:
- Anonymous signed session cookies isolate every visitor's history and files.
- Per-IP sliding-window rate limits + global/per-IP download concurrency caps.
- Download size cap enforced before and during download.
- Ephemeral-storage hygiene: a janitor thread deletes files past their TTL.
- Thumbnail proxy only serves allowlisted YouTube image hosts, size-capped.
"""
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config, database, downloader, security
from .database import db


# --------------------------------------------------------------- lifespan ---

@asynccontextmanager
async def lifespan(app):
    # Disk hygiene: prune on boot, then periodically (TTL files + rate-limit keys).
    try:
        downloader.cleanup_old_files()
    except Exception:
        pass

    import threading

    stop = threading.Event()

    def janitor():
        while not stop.wait(config.JANITOR_INTERVAL_SECONDS):
            try:
                downloader.cleanup_old_files()
                security.limiter.prune()
            except Exception:
                pass

    threading.Thread(target=janitor, daemon=True, name="vfp-janitor").start()
    yield
    stop.set()


app = FastAPI(title="YTVidSave", version="1.0.0", lifespan=lifespan)


# --------------------------------------------------------- session cookie ---

@app.middleware("http")
async def session_middleware(request: Request, call_next):
    token = request.cookies.get(config.SESSION_COOKIE_NAME)
    if not security.verify_session_token(token):
        token = security.new_session_token()
        request.state.new_session = True
    request.state.session_token = token
    response = await call_next(request)
    if getattr(request.state, "new_session", False):
        response.set_cookie(
            config.SESSION_COOKIE_NAME,
            token,
            httponly=True,
            samesite="lax",
            max_age=config.SESSION_COOKIE_MAX_AGE,
            path="/",
        )
    return response


# ------------------------------------------------------------- helpers ------

def _session_id(request: Request):
    return security.session_id_from_token(request.state.session_token)


def _rate_limited(request: Request, key_prefix: str, limit: int, window: int):
    """Return a JSONResponse with 429 if over limit, else None."""
    allowed, retry = security.limiter.allow(f"{key_prefix}:{security.client_ip(request)}", limit, window)
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry)},
            content={"detail": f"Too many requests. Please wait {retry} seconds and try again."},
        )
    return None


def _estimate_option_size(info, option):
    """Best-effort byte size of the chosen format (None when unknown).

    Uses the raw integer ``bytes`` field (only present when the source
    reported a file size); display strings are never compared numerically.
    """
    kind = option.get("kind")
    fid = str(option.get("format_id") or "")
    if kind == "video":
        for f in info.get("videos") or []:
            if str(f.get("format_id")) == fid:
                return f.get("bytes")
    elif kind == "audio":
        sizes = [f.get("bytes") for f in (info.get("audios") or []) if f.get("bytes")]
        return max(sizes) if sizes else None
    return None


# ------------------------------------------------------------ static --------

app.mount("/static", StaticFiles(directory=config.BASE_DIR / "static"), name="static")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(config.BASE_DIR / "static" / "index.html")


# ------------------------------------------------------------ endpoints -----

@app.get("/api/health")
async def health():
    """Liveness + readiness probe for Render (see render.yaml healthCheckPath)."""
    try:
        db.list_history(None)  # exercises the SQLite connection
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "service": "ytvidsave",
        "version": "1.0.0",
        "ffmpeg": downloader.resolve_ffmpeg() is not None,
        "storage": "ephemeral (files are temporary and auto-expire)",
    }


@app.get("/api/status")
async def status():
    return downloader.get_status()


@app.post("/api/info")
async def info(req: dict, request: Request):
    resp = _rate_limited(request, "vfp-info", config.RATE_INFO_PER_HOUR, 3600)
    if resp:
        return resp
    url = req.get("url")
    if not isinstance(url, str):
        raise HTTPException(status_code=400, detail="url is required")
    normalized, err = downloader.validate_url(url)
    if err:
        raise HTTPException(status_code=400, detail=err)
    try:
        return await run_in_threadpool(downloader.get_video_info, normalized)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # network / unexpected
        raise HTTPException(status_code=502, detail=f"Could not fetch video info: {exc}")


@app.post("/api/download")
async def download(req: dict, request: Request):
    ip = security.client_ip(request)

    resp = _rate_limited(request, "vfp-dl-hour", config.RATE_DOWNLOADS_PER_HOUR, 3600)
    if resp is None:
        resp = _rate_limited(request, "vfp-dl-day", config.RATE_DOWNLOADS_PER_DAY, 86400)
    if resp:
        return resp

    data = req
    url = data.get("url")
    # Accept the flat frontend payload {url, kind, format_id, label, ext, …}
    # as well as a nested {option: {…}} object.
    option = data.get("option") if isinstance(data.get("option"), dict) else {
        k: data.get(k) for k in ("kind", "format_id", "label", "ext", "direct")
    }
    if not isinstance(url, str) or not url.strip():
        raise HTTPException(status_code=400, detail="url is required")
    if not option.get("kind"):
        raise HTTPException(status_code=400, detail="option with kind is required")

    normalized, err = downloader.validate_url(url)
    if err:
        raise HTTPException(status_code=400, detail=err)

    # Concurrency gates: per-IP first (clearer message), then global capacity.
    job_id = uuid.uuid4().hex
    ok, reason = security.concurrency.try_acquire(
        job_id, ip, config.MAX_CONCURRENT_DOWNLOADS, config.MAX_CONCURRENT_PER_IP
    )
    if not ok:
        if reason == "busy_ip":
            raise HTTPException(status_code=429, detail="You already have a download in progress. Please wait for it to finish.")
        raise HTTPException(status_code=503, detail="Server is busy — too many downloads in progress. Please try again in a minute.")

    try:
        info = await run_in_threadpool(downloader.get_video_info, normalized)
    except ValueError as exc:
        security.concurrency.release(job_id)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        security.concurrency.release(job_id)
        raise HTTPException(status_code=502, detail=f"Could not fetch video info: {exc}")

    size_estimate = _estimate_option_size(info, option)
    if size_estimate and size_estimate > config.MAX_FILE_BYTES:
        security.concurrency.release(job_id)
        raise HTTPException(status_code=413, detail="This file is larger than the allowed download size limit. Please choose a smaller video or format.")

    downloader.start_download(
        normalized,
        option,
        thumbnail=data.get("thumbnail") or info.get("thumbnail"),
        session_token=_session_id(request),
        on_done=lambda jid: security.concurrency.release(job_id),
        job_id=job_id,
    )
    return {"job_id": job_id}


@app.get("/api/job/{job_id}")
async def job(job_id: str):
    job = downloader.get_job(job_id)
    if job is None:
        job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/api/files/{job_id}")
async def serve_file(job_id: str, request: Request):
    rec = db.get_job(job_id)
    if rec is None or rec.get("status") != "complete" or not rec.get("file_path"):
        raise HTTPException(status_code=404, detail="File not found")
    if rec.get("session_token") != _session_id(request):
        raise HTTPException(status_code=404, detail="File not found")
    path = Path(rec["file_path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File has expired and was cleaned up")
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=path.name,
        headers={"Content-Disposition": f'attachment; filename="{path.name}"'},
    )


@app.get("/api/history")
async def history(request: Request):
    return {"items": db.list_history(_session_id(request))}


@app.post("/api/history/clear")
async def clear_history(request: Request):
    db.clear_history(_session_id(request))
    return {"ok": True}


@app.delete("/api/history/{record_id}")
async def delete_history_record(record_id: int, request: Request):
    ok = db.delete_record(record_id, _session_id(request))
    if not ok:
        raise HTTPException(status_code=404, detail="Record not found")
    return {"ok": True}


# ------------------------------------------------- thumbnail proxy (safe) ---

from urllib.parse import urlparse  # noqa: E402

_THUMB_TYPE_MAP = (".jpg", ".jpeg", ".png", ".webp")


@app.get("/api/thumbnail")
async def proxy_thumbnail(url: str, request: Request):
    """Proxy YouTube thumbnails so the page never hits mixed-content warnings.

    Only allowlisted YouTube image hosts are served, responses are size-capped,
    and the result is cached briefly on disk.
    """
    if not url.startswith("http") or len(url) > config.MAX_URL_LENGTH:
        raise HTTPException(status_code=400, detail="Invalid thumbnail URL")
    host = (urlparse(url).hostname or "").lower()
    if host not in config.THUMB_HOSTS:
        raise HTTPException(status_code=400, detail="Thumbnail host not allowed")

    cache_path = config.THUMB_CACHE_DIR / (uuid.uuid5(uuid.NAMESPACE_URL, url).hex + ".img")
    try:
        if cache_path.exists():
            data = cache_path.read_bytes()
        else:
            async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
                r = await client.get(url, headers={"User-Agent": "YTVidSave"})
                if r.status_code != 200:
                    raise HTTPException(status_code=502, detail="Thumbnail fetch failed")
                ctype = r.headers.get("content-type", "")
                if not ctype.startswith("image/"):
                    raise HTTPException(status_code=400, detail="URL is not an image")
                data = r.content
            if len(data) > config.THUMB_MAX_BYTES:
                raise HTTPException(status_code=413, detail="Thumbnail too large")
            cache_path.write_bytes(data)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Thumbnail fetch failed: {exc}")

    # Pick content type from magic bytes (never trust the upstream header alone).
    ctype = "image/jpeg"
    if data.startswith(b"\x89PNG"):
        ctype = "image/png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        ctype = "image/webp"
    return Response(content=data, media_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
