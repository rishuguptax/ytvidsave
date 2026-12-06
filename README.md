# YTVidSave

A complete, professional YouTube video downloader. Paste a YouTube link, pick a format,
and download videos (MP4) or audio (MP3 / M4A) with real-time progress, format
selection, and a built-in download history.

Two ways to run it:

- **On your own computer** (Windows 11 / macOS / Linux) — fully local, no accounts.
- **On the free cloud** via [Render](https://render.com) — a public URL anyone in the
  world can open, with your own `.com` domain attachable later at no extra cost.

> ⚠️ **Please use responsibly.** YTVidSave is a tool for downloading content **you
> own or have explicit permission to download**. Respect copyright and the Terms of
> Service of the platforms you use. Private, members-only, age-restricted and
> DRM-protected videos cannot be downloaded — the app will simply report that they are
> unavailable.

---

## 🚀 Quick start (Windows 11)

**You only need to double-click one file.**

### Step 1 — Install Python (one time)

Download and install Python 3.10 or newer from **https://www.python.org/downloads/**
> During installation, **tick "Add Python to PATH"** — this is important.

### Step 2 — Run YTVidSave

1. Open the folder you received (`ytvidsave`).
2. Double-click **`start.bat`**.
3. The first run may take a minute while it installs the required packages automatically.
4. Your browser opens automatically at **http://127.0.0.1:8000** — done!

To stop: close the black server window (or press `Ctrl+C` in it).

Downloaded files are saved in the **`downloads`** folder next to `start.bat`.

### Optional — make it start with Windows

Right-click **`install-startup.ps1`** → **Run with PowerShell**.
YTVidSave will then start automatically every time you sign in.
To remove it later: press `Win+R`, type `shell:startup`, delete the "YTVidSave" shortcut.

---

## 🖥️ macOS / Linux

```bash
cd ytvidsave
chmod +x run.sh
./run.sh
```

Then open **http://127.0.0.1:8000**.

---

## ☁️ Deploy to the cloud for free (Render)

The project is deployment-ready: `render.yaml` (build/start commands, health check,
environment variables) is included and Render applies it automatically.

### Step 1 — Upload the code to GitHub

1. Go to **https://github.com** and sign up / sign in (free).
2. Click **+ New repository** (top-right).
3. Name it `ytvidsave`, keep it **Public**, click **Create repository**.
4. On the repository page click **Add file → Upload files**.
5. Drag the **contents** of the `ytvidsave` folder onto the page (not the folder
   itself), or click *choose your files* and select everything.
6. Scroll down, click **Commit changes**. (You can ignore the git commands — the upload
   button works without installing anything.)

### Step 2 — Deploy on Render (free plan, no credit card)

1. Go to **https://render.com** and sign up with your GitHub account (free).
2. Click **New + → Web Service**.
3. Under "Connect to Git", choose your GitHub account and the `ytvidsave`
   repository, then **Connect**.
4. Keep the defaults — Render detects `render.yaml` and fills in:
   - **Runtime**: Python
   - **Build command**: `pip install -r requirements.txt`
   - **Start command**: `uvicorn server.main:app --host 0.0.0.0 --port $PORT`
   - **Plan**: Free (default)
   - **Health check path**: `/api/health`
5. Click **Create Web Service** and wait ~2–5 minutes for the first build.
6. When it finishes, your site is live at its **`*.onrender.com`** URL — open it,
   it's already public and HTTPS-secured.

### Step 3 (later) — use your own .com domain

1. In your Render dashboard, open the web service → **Settings → Custom Domains**.
2. Click **Add custom domain**, enter your domain (e.g. `downloads.example.com`).
3. Render shows 2 DNS records to add at your domain registrar (a CNAME or A records).
   Add them, click **Verify** — Render issues and renews the TLS certificate
   automatically and redirects HTTP → HTTPS.
4. The free **Hobby** workspace includes **2 custom domains at no charge**
   (additional domains are $0.25/month each). No payment method is required to add
   the first two.

### 📌 What the free tier means (honest limitations)

- **Sleeps after 15 minutes of no traffic.** The first visitor after a quiet period
  waits ~30–60 seconds while the instance wakes up. This is a Render free-tier rule —
  no code can avoid it.
- **Ephemeral disk.** Anything written to disk (downloaded files, history database,
  thumbnail cache) is **wiped when the service restarts or redeploys**, and files are
  also auto-deleted after 6 hours by design. Download history therefore does not
  survive restarts on the free plan. (A persistent database would require Render's
  paid Postgres.)
- **Resource limits.** Free instances get 512 MB RAM and a fraction of a CPU, so the
  server runs at most **2 downloads in parallel** (1 per visitor) — others see a
  friendly "server is busy" message.
- **Bandwidth is metered** (a few GB/month included on the free workspace; the app
  enforces a 1 GB max file size per download).
- **YouTube may block datacenter IPs.** Free cloud servers sometimes get temporary
  403/429 responses from YouTube, which shows up as "YouTube kept refusing the request".
  This is YouTube's side, not an app bug — it is intermittent, and the same site works
  perfectly when run locally (where your home IP is used).
- Render's free web services are officially intended for **tests, demos and hobby
  projects**, not critical production workloads.

### 🔧 Environment variables (all optional — defaults are built in)

`render.yaml` already sets the production values; you can view/change them in Render
under your service → **Environment**.

| Variable | Default | Purpose |
|---|---|---|
| `VFP_SECRET_KEY` | *(auto-generated by Render)* | Signs the anonymous session cookies |
| `VFP_MAX_CONCURRENT_DOWNLOADS` | `2` | Global download slots |
| `VFP_MAX_CONCURRENT_PER_IP` | `1` | Simultaneous downloads per visitor |
| `VFP_RATE_INFO_PER_HOUR` | `40` | Analyze requests per IP per hour |
| `VFP_RATE_DOWNLOADS_PER_HOUR` | `3` | Downloads per IP per hour |
| `VFP_RATE_DOWNLOADS_PER_DAY` | `8` | Downloads per IP per day |
| `VFP_MAX_FILE_BYTES` | `1073741824` (1 GiB) | Maximum file size per download |
| `VFP_FILE_TTL_HOURS` | `6` | Files older than this are auto-deleted |
| `PORT` | *(set by Render)* | Port to listen on (already handled) |

---

## 🎬 How to use

1. Copy the URL of a **public** YouTube video (from youtube.com, youtu.be, or Shorts).
2. Paste it into the input box and click **Analyze** (or press Enter).
3. Review the video information and thumbnail.
4. Choose a format:
   - **Video tab** — MP4/WebM in the available resolutions. Higher resolutions are listed first; the first entry is marked "Best".
   - **Audio tab** — MP3 (192 kbps), M4A (256 kbps), or the native audio stream.
5. Click **Download**. Watch the live progress bar (percent, size, speed, time left).
6. When finished, click **Save file** — your browser saves it to your default downloads location.
7. Everything appears in the **Download history** section, where you can re-save or delete entries.

---

## 🧩 What's inside

| Part | Technology |
|---|---|
| Backend (API + server) | Python 3.10+ / FastAPI / Uvicorn |
| Video engine | yt-dlp (open-source) |
| Merging & audio extraction | FFmpeg (bundled automatically via `imageio-ffmpeg`; a system FFmpeg is used if installed) |
| History database | SQLite (`data/ytvidsave.db`) |
| Frontend | HTML5 / CSS3 / vanilla JavaScript — no build step |
| Deployment | Render (free web service) via `render.yaml` |

---

## 🔒 Security & privacy (hosted edition)

- **Anonymous sessions.** Every visitor gets a signed, HttpOnly session cookie. Download
  history and downloaded files are strictly isolated per session — no visitor can see,
  download, or delete another visitor's files.
- **Rate limiting.** Per-IP sliding-window limits on analyzing (40/hour) and starting
  downloads (3/hour, 8/day), with proper HTTP 429 responses.
- **Concurrency & size caps.** At most 2 downloads run at once (1 per IP); files
  larger than 1 GiB are rejected before and during download.
- **Ephemeral storage.** Files are temporary by design (auto-deleted after 6 hours or
  on restart); a janitor thread continuously cleans expired files, partial downloads,
  and stale records.
- **Thumbnail proxy.** Only YouTube's own image hosts (`i.ytimg.com`, `yt3/yt4.ggpht.com`)
  are proxied, responses are size-capped and content-type-checked — no open proxy,
  no SSRF.
- **Strict URL gate.** Only single public YouTube videos are accepted (youtube.com /
  youtu.be watch, Shorts, embed, live, `v/`). Playlists and non-YouTube sites are
  rejected.
- **Compliance.** Private, age-restricted, members-only, and DRM-protected content is
  never fetched — those are refused up front with a clear message. The site shows a
  responsible-use notice to every visitor.

When you run YTVidSave **locally**, everything stays on your machine: history is
a local SQLite file (`data/ytvidsave.db`) you can delete any time, and thumbnails are
cached under `data/thumbnails`.

---

## 🛠️ Troubleshooting

| Problem | Solution |
|---|---|
| "Python was not found" | Install Python from python.org with **"Add Python to PATH"** enabled, then re-run `start.bat`. |
| Port 8000 is already in use | Close the other program, or edit `start.bat` / `run.sh` and change `--port 8000` to another number (e.g. `--port 8080`). Then open that port in your browser. |
| "This video is unavailable / private / age-restricted" | The video cannot be downloaded — this is a YouTube restriction, not an app bug. Only public videos work. |
| Download stalls at 99% or "Finalizing" | Large files need time to merge; wait a minute. If it fails, try a lower resolution. |
| A video offers no MP4 above 720p | YouTube serves some videos as WebM only; pick the WebM option — it plays in all modern browsers. |
| `pip` fails during first run | Check your internet connection and re-run `start.bat`. |
| (Render) First visitor is slow | The free instance sleeps after 15 idle minutes; waking takes ~30–60 s. Normal free-tier behavior. |
| (Render) "YouTube kept refusing the request" | YouTube is throttling the cloud IP. Wait a few minutes or run locally. Intermittent by nature. |
| (Render) History/files disappeared after redeploy | The free tier's disk is ephemeral and files auto-expire after 6 h — by design. |

---

## 📁 Project structure

```
ytvidsave/
├── start.bat                 # Windows launcher (double-click this)
├── run.sh                    # macOS / Linux launcher
├── install-startup.ps1       # Optional: auto-start on Windows sign-in
├── render.yaml               # Render.com deployment blueprint (auto-detected)
├── runtime.txt               # Python version pin for Render
├── requirements.txt          # Python packages (auto-installed)
├── README.md                 # This file
├── server/                   # FastAPI backend
│   ├── main.py               #   web app + JSON API (+ health check, sessions, limits)
│   ├── security.py           #   session tokens, rate limiter, concurrency guard
│   ├── downloader.py         #   yt-dlp engine, progress tracking, FFmpeg
│   ├── database.py           #   SQLite history (session-scoped)
│   └── config.py             #   settings & folders (env-driven)
├── static/                   # Frontend (served by the backend)
│   ├── index.html
│   ├── css/style.css
│   └── js/app.js
├── downloads/                # Downloaded files appear here (temporary when hosted)
└── data/                     # SQLite database + thumbnail cache (created automatically)
```

---

## 🔧 Developer notes

Run the server manually:

```bash
pip install -r requirements.txt
python -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

On Render the start command is `uvicorn server.main:app --host 0.0.0.0 --port $PORT`
(the `PORT` variable is injected by Render).

Main API endpoints: `GET /api/health` (liveness/readiness probe), `POST /api/info`
(analyze URL), `POST /api/download` (start job), `GET /api/job/{id}` (progress),
`GET /api/history`, `GET /api/files/{id}` (completed file), `DELETE /api/history/{id}`,
`GET /api/status`.

Made with 💙 by YTVidSave.
