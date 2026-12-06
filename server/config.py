"""YTVidSave - application configuration.

All tunables are environment-variable driven so the same code runs locally
(start.bat / run.sh) and on Render (render.yaml sets the production values).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DOWNLOAD_DIR = BASE_DIR / "downloads"
DATA_DIR = BASE_DIR / "data"
THUMB_CACHE_DIR = DATA_DIR / "thumbnails"
DB_PATH = DATA_DIR / "ytvidsave.db"

# --- Server -----------------------------------------------------------------
# Render (and most PaaS) provide PORT and expect 0.0.0.0. Locally start.bat /
# run.sh override both with explicit uvicorn flags (127.0.0.1:8000).
HOST = os.getenv("VFP_HOST", os.getenv("HOST", "0.0.0.0"))
PORT = int(os.getenv("PORT", os.getenv("VFP_PORT", "8000")))

# --- Anonymous session cookie ------------------------------------------------
SESSION_COOKIE_NAME = "vfp_session"
SESSION_COOKIE_MAX_AGE = 60 * 60 * 24 * 30   # 30 days
# Sign session tokens so they cannot be forged. Render injects a generated
# secret via render.yaml; locally a dev default is used (single user, localhost).
SECRET_KEY = os.getenv("VFP_SECRET_KEY", "dev-only-change-me-in-production")

# --- Download engine ----------------------------------------------------------
MAX_CONCURRENT_DOWNLOADS = int(os.getenv("VFP_MAX_CONCURRENT_DOWNLOADS", "2"))
MAX_CONCURRENT_PER_IP = int(os.getenv("VFP_MAX_CONCURRENT_PER_IP", "1"))
MAX_FILE_BYTES = int(os.getenv("VFP_MAX_FILE_BYTES", str(1024 ** 3)))  # 1 GiB
YTDLP_SOCKET_TIMEOUT = int(os.getenv("VFP_YTDLP_SOCKET_TIMEOUT", "30"))

# --- Rate limits (sliding window, per client IP) ------------------------------
RATE_INFO_PER_HOUR = int(os.getenv("VFP_RATE_INFO_PER_HOUR", "40"))
RATE_DOWNLOADS_PER_HOUR = int(os.getenv("VFP_RATE_DOWNLOADS_PER_HOUR", "3"))
RATE_DOWNLOADS_PER_DAY = int(os.getenv("VFP_RATE_DOWNLOADS_PER_DAY", "8"))

# --- Storage lifecycle (Render free tier has an ephemeral disk) ---------------
FILE_TTL_HOURS = int(os.getenv("VFP_FILE_TTL_HOURS", "6"))
JANITOR_INTERVAL_SECONDS = int(os.getenv("VFP_JANITOR_INTERVAL", "600"))

# --- Thumbnail proxy -----------------------------------------------------------
THUMB_MAX_BYTES = 2 * 1024 * 1024  # 2 MiB

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}

# Hosts allowed for the thumbnail proxy (prevents open-redirect / SSRF abuse).
THUMB_HOSTS = {"i.ytimg.com", "yt3.ggpht.com", "yt4.ggpht.com"}

MAX_URL_LENGTH = 2048

for _dir in (DOWNLOAD_DIR, DATA_DIR, THUMB_CACHE_DIR):
    _dir.mkdir(parents=True, exist_ok=True)
