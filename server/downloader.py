"""yt-dlp powered video analysis and downloading for YTVidSave.

Responsibilities:
- Validate YouTube URLs (videos only: watch, Shorts, embed, live).
- Extract public video metadata and available formats.
- Run downloads in a thread pool with real-time progress hooks.
- Merge adaptive video+audio streams and extract audio via FFmpeg.
"""
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import yt_dlp
from yt_dlp.utils import DownloadError

from . import config
from .database import db

# Matches: youtube.com/watch?v=..., /shorts/..., /embed/..., /live/..., youtu.be/...
_URL_RE = re.compile(
    r"^(https?://)?((?:www|m|music)\.)?(youtube\.com|youtu\.be)/"
    r"(?:watch\?v=|shorts/|embed/|live/|v/)?[\w-]{6,}"
)

_executor = ThreadPoolExecutor(max_workers=config.MAX_CONCURRENT_DOWNLOADS)
_jobs: dict = {}          # job_id -> live progress state (in memory)
_jobs_lock = threading.Lock()
_ffmpeg_cache = None


def resolve_ffmpeg():
    """Locate an FFmpeg binary: system PATH first, bundled fallback second."""
    global _ffmpeg_cache
    if _ffmpeg_cache is not None:
        return _ffmpeg_cache or None
    exe = shutil.which("ffmpeg")
    if not exe:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            exe = None
    _ffmpeg_cache = exe
    return exe


def validate_url(raw_url):
    """Return (normalized_url, None) or (None, friendly_error)."""
    if not raw_url or not raw_url.strip():
        return None, "Please enter a YouTube link."
    url = raw_url.strip()
    if len(url) > config.MAX_URL_LENGTH:
        return None, "That link is too long to be valid."
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    m = _URL_RE.match(url)
    if not m:
        return None, (
            "That doesn't look like a YouTube video link. "
            "Use something like https://www.youtube.com/watch?v=..."
        )
    host = (m.group(2) or "") + m.group(3)
    if host not in config.YOUTUBE_HOSTS:
        return None, "Only YouTube video links are supported."
    return url, None


def _friendly_error(exc) -> str:
    msg = str(exc) or exc.__class__.__name__
    mapping = [
        ("size limit", "This file is larger than the allowed download size limit. Please choose a smaller video or format."),
        ("private video", "This video is private. Only public videos you can access can be downloaded."),
        ("is private", "This video is private. Only public videos you can access can be downloaded."),
        ("unavailable", "This video is unavailable — it may have been deleted or made private."),
        ("has been removed", "This video has been removed by the uploader or YouTube."),
        ("geo-restricted", "This video is not available in your region."),
        ("not available in your country", "This video is not available in your region."),
        ("age-restricted", "This video is age-restricted and cannot be downloaded."),
        ("requires authentication", "This video requires signing in to YouTube."),
        ("sign in", "This video requires signing in to YouTube."),
        ("copyright", "This content is protected and cannot be downloaded."),
        ("does not refer to a valid video", "This video does not exist or the link is invalid."),
        ("http error 404", "This video does not exist or the link is invalid."),
        ("http error 403", "Access to this video was refused by YouTube."),
        ("requested format not available", "The requested format is not available for this video."),
        ("requested format is not available", "The requested format is not available for this video."),
        ("unable to extract", "YouTube did not provide downloadable streams for this video."),
        ("giving up after", "YouTube kept refusing the request. Please try again in a few minutes."),
        ("ffmpeg not found", "The media tool FFmpeg is missing or failed. Please install FFmpeg."),
        ("unable to locate ffmpeg", "The media tool FFmpeg is missing or failed. Please install FFmpeg."),
        ("postprocessing", "A processing step with FFmpeg failed. Please try a different format."),
        ("error opening output", "FFmpeg could not write the output file. Please try a different format."),
        ("does not contain any stream", "The video does not contain an audio track, so audio cannot be extracted."),
        ("no formats", "No downloadable formats were found for this video."),
        ("video unavailable", "This video is unavailable."),
        ("certificate verify failed", "Could not establish a secure connection to YouTube. Check your internet connection, VPN or proxy settings and try again."),
        ("ssl", "Could not establish a secure connection to YouTube. Check your internet connection, VPN or proxy settings and try again."),
        ("unable to download webpage", "Could not reach YouTube. Check your internet connection (or VPN/proxy settings) and try again."),
        ("unable to download api page", "Could not reach YouTube. Check your internet connection (or VPN/proxy settings) and try again."),
        ("connection", "A network connection problem occurred. Check your internet connection and try again."),
        ("timed out", "The request timed out. Check your internet connection and try again."),
        ("name or service not known", "Your computer could not resolve YouTube's address (DNS problem). Check your network."),
        ("temporary failure in name resolution", "Your computer could not resolve YouTube's address (DNS problem). Check your network."),
    ]
    low = msg.lower()
    for key, friendly in mapping:
        if key in low:
            return friendly
    if len(msg) > 220:
        msg = msg[:220] + "…"
    return msg



def _normalize_formats(info):
    """Return the format list; synthesize a single entry for direct media URLs."""
    formats = [f for f in (info.get("formats") or []) if f.get("format_id")]
    if not formats and info.get("url"):
        ext = info.get("ext") or ""
        if not ext:
            ext = os.path.splitext(str(info.get("url", "")).split("?")[0])[1].lstrip(".").lower()
        formats = [{
            "format_id": "direct",
            "ext": ext or "mp4",
            "vcodec": info.get("vcodec") or "unknown",
            "acodec": info.get("acodec") or "unknown",
            "height": info.get("height"),
            "fps": info.get("fps"),
            "filesize": info.get("filesize") or info.get("filesize_approx"),
        }]
    return formats


def _fmt_size(size):
    if not size:
        return None
    return int(size)


def get_video_info(url: str) -> dict:
    """Extract public metadata + curated format lists for a YouTube video URL."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "noprogress": True,
        "socket_timeout": config.YTDLP_SOCKET_TIMEOUT,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except DownloadError as exc:
        raise ValueError(_friendly_error(exc))
    except Exception as exc:  # network hiccups, unexpected yt-dlp errors
        raise ValueError(_friendly_error(exc))

    if not info or info.get("is_playlist"):
        raise ValueError("Please use a link to a single video (playlists are not supported).")

    availability = info.get("availability")
    if availability in ("unavailable", "private", "needs_auth", "subscriber_only", "premium"):
        raise ValueError(
            "This video is not publicly accessible (private, members-only or unavailable). "
            "Only public videos you have permission to view can be downloaded."
        )

    formats = _normalize_formats(info)
    if not formats:
        raise ValueError("No downloadable formats were found for this video.")

    def _vc(f):
        v = f.get("vcodec")
        return v if v is not None and v != "" else "unknown"

    def _ac(f):
        a = f.get("acodec")
        return a if a is not None and a != "" else "unknown"

    def is_video_only(f):
        return _vc(f) != "none" and _ac(f) == "none"

    def is_audio_only(f):
        return _ac(f) != "none" and _vc(f) == "none"

    def is_muxed(f):
        return _vc(f) != "none" and _ac(f) != "none"

    video_only = [f for f in formats if is_video_only(f)]
    audio_only = [f for f in formats if is_audio_only(f)]
    muxed = [f for f in formats if is_muxed(f)]

    ffmpeg_ok = resolve_ffmpeg() is not None

    def fkey(f):
        return (
            f.get("height") or 0,
            f.get("fps") or 0,
            f.get("filesize") or f.get("filesize_approx") or 0,
        )

    # ---- Video options -------------------------------------------------
    videos = []
    seen = set()
    # Adaptive streams (video-only) need FFmpeg to merge with audio.
    pool = video_only if ffmpeg_ok else []
    for f in sorted(pool, key=fkey, reverse=True):
        ext = (f.get("ext") or "mp4").lower()
        key = (ext, f.get("height"), f.get("fps"))
        if key in seen:
            continue
        seen.add(key)
        videos.append({
            "kind": "video",
            "format_id": f["format_id"],
            "ext": ext,
            "height": f.get("height"),
            "fps": f.get("fps"),
            "vcodec": f.get("vcodec"),
            "size": _fmt_size(f.get("filesize") or f.get("filesize_approx")),
            "bytes": f.get("filesize") or f.get("filesize_approx"),
            "adaptive": True,
        })
    # Muxed streams (video+audio in one file) work without FFmpeg.
    for f in sorted(muxed, key=fkey, reverse=True):
        key = ("muxed", (f.get("ext") or "").lower(), f.get("height"))
        if key in seen:
            continue
        seen.add(key)
        videos.append({
            "kind": "video",
            "format_id": f["format_id"],
            "ext": (f.get("ext") or "mp4").lower(),
            "height": f.get("height"),
            "fps": f.get("fps"),
            "vcodec": f.get("vcodec"),
            "size": _fmt_size(f.get("filesize") or f.get("filesize_approx")),
            "bytes": f.get("filesize") or f.get("filesize_approx"),
            "adaptive": False,
        })
    videos = videos[:14]

    # ---- Audio options -------------------------------------------------
    audios = []
    best_audio = max(
        audio_only,
        key=lambda x: x.get("filesize") or x.get("filesize_approx") or 0,
        default=None,
    )
    if best_audio:
        base_bytes = best_audio.get("filesize") or best_audio.get("filesize_approx")
        audios.append({
            "kind": "audio",
            "codec": "mp3",
            "label": "MP3 • 192 kbps",
            "ext": "mp3",
            "size": _fmt_size(base_bytes),
            "bytes": base_bytes,
            "format_id": best_audio["format_id"],
            "direct": False,
        })
        audios.append({
            "kind": "audio",
            "codec": "m4a",
            "label": "M4A • 256 kbps",
            "ext": "m4a",
            "size": _fmt_size(base_bytes),
            "bytes": base_bytes,
            "format_id": best_audio["format_id"],
            "direct": False,
        })
        native = next(
            (f for f in sorted(audio_only, key=fkey, reverse=True)
             if (f.get("ext") or "").lower() in ("webm", "opus", "ogg")),
            None,
        )
        if native:
            audios.append({
                "kind": "audio",
                "codec": (native.get("acodec") or "opus"),
                "label": f"{(native.get('ext') or 'webm').upper()} • native audio",
                "ext": (native.get("ext") or "webm").lower(),
                "size": _fmt_size(native.get("filesize") or native.get("filesize_approx")),
                "bytes": native.get("filesize") or native.get("filesize_approx"),
                "format_id": native["format_id"],
                "direct": True,
            })

    if not videos and not audios:
        raise ValueError("No downloadable formats were found for this video.")

    upload_date = info.get("upload_date") or ""
    if upload_date and len(upload_date) == 8:
        try:
            upload_date = datetime.strptime(upload_date, "%Y%m%d").strftime("%b %d, %Y")
        except ValueError:
            upload_date = ""

    return {
        "title": info.get("title") or "Untitled video",
        "channel": info.get("uploader") or info.get("channel") or "Unknown channel",
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "view_count": info.get("view_count"),
        "upload_date": upload_date,
        "is_live": bool(info.get("is_live")),
        "has_ffmpeg": ffmpeg_ok,
        "videos": videos,
        "audios": audios,
    }


def _convert_audio(src, codec, ffmpeg_bin):
    """Re-encode a downloaded audio stream to MP3 or M4A via FFmpeg directly.

    Implemented manually (instead of yt-dlp's FFmpegExtractAudio) so the app keeps
    full control of the conversion step and never depends on a separate ffprobe.
    """
    if not ffmpeg_bin:
        raise ValueError("FFmpeg is required to create MP3/M4A audio files but was not found.")
    out = str(Path(src).with_suffix(f".{codec}"))
    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn"]
    if codec == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", "192k"]
    else:
        cmd += ["-c:a", "aac", "-b:a", "256k"]
    cmd.append(out)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    except subprocess.TimeoutExpired:
        raise ValueError("Audio conversion timed out.")
    if proc.returncode != 0 or not os.path.isfile(out):
        tail = (proc.stderr or "").strip().splitlines()
        detail = tail[-1][:120] if tail else ""
        msg = "Audio conversion with FFmpeg failed"
        if detail:
            msg += f" ({detail})"
        raise ValueError(msg + ". Please try a different format.")
    return out


def _pick_best_audio(formats):
    audio = [f for f in formats if f.get("acodec") not in (None, "none")
             and f.get("vcodec") in (None, "none")]
    return max(audio, key=lambda x: x.get("filesize") or x.get("filesize_approx") or 0,
               default=None)


def start_download(url, option, thumbnail=None, session_token=None, on_done=None, job_id=None):
    """Queue a download job and return its job_id."""
    if not job_id:
        job_id = uuid.uuid4().hex
    db.create_job(
        job_id, url, "Analyzing video…", option.get("kind", "video"),
        option.get("label") or option.get("format_id", ""), option.get("ext"),
        thumbnail=thumbnail, session_token=session_token,
    )
    with _jobs_lock:
        _jobs[job_id] = {"status": "queued", "progress": 0}
    _executor.submit(_run_download, job_id, url, option, on_done=on_done)
    return job_id


def _run_download(job_id, url, option, on_done=None):
    kind = option.get("kind", "video")
    state = {"last_db_write": 0.0}

    def hook(d):
        with _jobs_lock:
            job = _jobs.setdefault(job_id, {})
            status = d.get("status")
            if status == "downloading":
                downloaded = d.get("downloaded_bytes") or 0
                total = d.get("total_bytes") or d.get("total_bytes_est") or 0
                pct = 100.0 * downloaded / total if total else job.get("progress", 0)
                if config.MAX_FILE_BYTES and downloaded > config.MAX_FILE_BYTES:
                    raise DownloadError("download exceeds the configured size limit")
                job.update({
                    "status": "downloading",
                    "progress": round(min(pct, 99.9), 1),
                    "downloaded": downloaded,
                    "total": total,
                    "speed": d.get("speed"),
                    "eta": d.get("eta"),
                })
            elif status == "finished":
                job.update({"status": "processing", "progress": 100,
                            "speed": None, "eta": None})
            snapshot = dict(job)
        # Throttled persistence so the DB isn't written on every callback.
        now = time.monotonic()
        if status in ("downloading", "finished") and now - state["last_db_write"] > 1.0:
            state["last_db_write"] = now
            db.update_job(
                job_id,
                status=snapshot.get("status"),
                progress=snapshot.get("progress", 0),
                downloaded=snapshot.get("downloaded", 0),
                total=snapshot.get("total", 0),
                speed=snapshot.get("speed"),
                eta=snapshot.get("eta"),
            )

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "outtmpl": str(config.DOWNLOAD_DIR / f"{job_id}.%(ext)s"),
        "progress_hooks": [hook],
        "retries": 5,
        "fragment_retries": 5,
        "noprogress": True,
        "socket_timeout": config.YTDLP_SOCKET_TIMEOUT,
    }
    ffmpeg = resolve_ffmpeg()
    if ffmpeg and not shutil.which("ffmpeg"):
        # yt-dlp accepts a full binary path here and maps it onto the ffmpeg
        # program name, which is required for bundled FFmpeg binaries (e.g.
        # imageio-ffmpeg) that are neither named plain "ffmpeg" nor on PATH.
        ydl_opts["ffmpeg_location"] = ffmpeg

    try:
        # Re-validate the format against fresh metadata (links can expire).
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info or info.get("is_playlist"):
            raise ValueError("The link no longer points to a single downloadable video.")
        fmts = _normalize_formats(info)
        title = info.get("title") or "Untitled video"
        db.update_job(job_id, title=title)
        with _jobs_lock:
            _jobs.setdefault(job_id, {}).update({"title": title})

        if kind == "audio":
            if option.get("direct"):
                ydl_opts["format"] = option["format_id"]
            else:
                best = _pick_best_audio(fmts)
                has_audio = best is not None or (
                    info.get("acodec") not in (None, "", "none")
                    or info.get("audio_ext") not in (None, "", "none")
                    or any(f.get("acodec") not in (None, "", "none", "unknown") for f in fmts)
                )
                if not has_audio:
                    raise ValueError(
                        "This video does not contain an audio track, so audio extraction is not possible."
                    )
                ydl_opts["format"] = best["format_id"] if best else "bestaudio/best"
                # Conversion to MP3/M4A is performed manually after the download so we
                # control FFmpeg ourselves and never depend on a separate ffprobe.
        else:
            vid = next((f for f in fmts if f.get("format_id") == option.get("format_id")), None)
            if not vid:
                raise ValueError(
                    "The requested format is no longer available. Please analyze the video again."
                )
            if vid.get("format_id") == "direct":
                ydl_opts["format"] = "best"
            else:
                adaptive = vid.get("vcodec") not in (None, "none") and vid.get("acodec") in (None, "none")
                if adaptive:
                    ydl_opts["format"] = f"{vid['format_id']}+bestaudio/best"
                    if (vid.get("ext") or "").lower() == "mp4":
                        ydl_opts["merge_output_format"] = "mp4"
                else:
                    ydl_opts["format"] = vid["format_id"]

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            result = ydl.extract_info(url, download=True)

        # Locate the finished file (post-processing may change the extension).
        filepath = (result or {}).get("filepath")
        path = None
        if filepath and os.path.isfile(filepath):
            path = filepath
        else:
            candidates = sorted(
                (p for p in config.DOWNLOAD_DIR.glob(f"{job_id}.*")
                 if p.is_file() and p.suffix != ".part"),
                key=lambda p: p.stat().st_size,
                reverse=True,
            )
            if candidates:
                path = str(candidates[0])
        if not path:
            raise ValueError("The download finished but the file could not be located.")

        # Audio-only: convert the downloaded stream to the requested codec.
        if kind == "audio" and not option.get("direct") and option.get("codec") in ("mp3", "m4a"):
            target_ext = option["codec"]
            if os.path.splitext(path)[1].lstrip(".").lower() != target_ext:
                converted = _convert_audio(path, target_ext, ffmpeg)
                try:
                    Path(path).unlink()
                except OSError:
                    pass
                path = converted

        size = os.path.getsize(path)
        finished_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        db.update_job(
            job_id, status="complete", progress=100, file_path=path,
            file_size=size, ext=os.path.splitext(path)[1].lstrip(".") or None,
            downloaded=size, total=size, speed=None, eta=None, finished_at=finished_at,
        )
        with _jobs_lock:
            _jobs.setdefault(job_id, {}).update({
                "status": "complete", "progress": 100,
                "file_name": os.path.basename(path), "file_size": size,
            })
    except Exception as exc:
        err = _friendly_error(exc)
        finished_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        db.update_job(job_id, status="error", error=err, finished_at=finished_at)
        with _jobs_lock:
            _jobs.setdefault(job_id, {}).update({"status": "error", "error": err})
    finally:
        if on_done:
            try:
                on_done(job_id)
            except Exception:
                pass
        for p in config.DOWNLOAD_DIR.glob(f"{job_id}*.part"):
            try:
                p.unlink()
            except OSError:
                pass


def get_job(job_id):
    """Merge the persisted record with live progress state."""
    rec = db.get_job(job_id)
    if not rec:
        return None
    with _jobs_lock:
        live = _jobs.get(job_id, {})
    merged = dict(rec)
    for k, v in live.items():
        if v is not None:
            merged[k] = v
    # Survive server restarts: derive the display name from the stored path.
    if not merged.get("file_name") and merged.get("file_path"):
        merged["file_name"] = os.path.basename(str(merged["file_path"]))
    return merged


def get_status():
    return {
        "yt_dlp_version": yt_dlp.version.__version__,
        "ffmpeg": resolve_ffmpeg() is not None,
        "max_workers": config.MAX_CONCURRENT_DOWNLOADS,
    }


def cleanup_old_files(ttl_hours=config.FILE_TTL_HOURS):
    """Delete files past their TTL and prune their DB records (disk hygiene)."""
    cutoff = time.time() - ttl_hours * 3600
    removed = 0
    for p in config.DOWNLOAD_DIR.iterdir():
        try:
            if p.name == ".gitkeep" or p.is_dir():
                continue
            if p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
                removed += 1
        except OSError:
            pass
    db.prune_old_records(ttl_hours)
    return removed
