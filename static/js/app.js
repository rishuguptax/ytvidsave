/* ==========================================================================
   YTVidSave — frontend application logic
   ========================================================================== */
"use strict";

const $ = (sel, root = document) => (root || document).querySelector(sel);

const state = {
  info: null,
  selected: null,      // selected format option object
  activeTab: "video",
  jobTimer: null,
  activeJobId: null,
  lastJobPayload: null,
};

/* ------------------------------ helpers --------------------------------- */

function escapeHtml(str) {
  return String(str == null ? "" : str)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function fmtBytes(bytes) {
  if (bytes == null || isNaN(bytes)) return "—";
  if (bytes < 1024) return bytes + " B";
  const units = ["KB", "MB", "GB", "TB"];
  let v = bytes / 1024, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return v.toFixed(v >= 100 ? 0 : 1) + " " + units[i];
}

function fmtSpeed(speed) {
  if (!speed) return "—";
  return fmtBytes(speed) + "/s";
}

function fmtEta(eta) {
  if (eta == null || !isFinite(eta) || eta < 0) return "—";
  if (eta < 60) return Math.round(eta) + "s";
  const m = Math.floor(eta / 60), s = Math.round(eta % 60);
  return m + "m " + String(s).padStart(2, "0") + "s";
}

function fmtDuration(sec) {
  if (!sec) return "";
  sec = Math.round(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (h) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function fmtViews(n) {
  if (n == null) return "";
  try {
    return new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n) + " views";
  } catch (e) {
    return n + " views";
  }
}

function fmtDate(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (isNaN(d)) return "";
    return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" }).format(d);
  } catch (e) {
    return "";
  }
}

function fmtDateTime(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (isNaN(d)) return "";
    return new Intl.DateTimeFormat("en", {
      month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
    }).format(d);
  } catch (e) {
    return "";
  }
}

function toast(message, type = "info") {
  const box = $("#toasts");
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => {
    el.classList.add("out");
    setTimeout(() => el.remove(), 260);
  }, 4200);
}

function show(el, on = true) {
  el.classList.toggle("hidden", !on);
}

function setFetching(on) {
  const btn = $("#fetchBtn");
  btn.disabled = on;
  show($(".btn-spinner", btn), on);
  $(".btn-label", btn).textContent = on ? "Analyzing…" : "Analyze";
}

function showBtnSpinner(btn, on) {
  const spinner = btn.querySelector(".btn-spinner");
  if (spinner) spinner.hidden = !on;
  btn.disabled = on;
}

/* ------------------------------ API calls -------------------------------- */

async function api(path, options = {}) {
  const res = await fetch(path, options);
  let data = null;
  try { data = await res.json(); } catch (e) { /* non-JSON */ }
  if (!res.ok) {
    let msg = (data && (data.detail || data.message)) || `Request failed (${res.status})`;
    if (res.status === 429) {
      const retry = res.headers.get("Retry-After");
      msg = retry ? `Too many requests — please wait ${retry} seconds.` : "Too many requests — please slow down a little.";
    } else if (res.status === 503) {
      msg = "Server is busy — please try again in a moment.";
    }
    throw new Error(msg);
  }
  return data;
}

/* ------------------------------ compliance banner ------------------------ */

(function initComplianceBanner() {
  const banner = $("#complianceBanner");
  if (!banner) return;
  if (localStorage.getItem("vfp_banner") === "1") banner.classList.add("hidden");
  $("#bannerDismiss", banner).addEventListener("click", () => {
    banner.classList.add("hidden");
    localStorage.setItem("vfp_banner", "1");
  });
})();

/* ------------------------------ system status ---------------------------- */

async function loadStatus() {
  try {
    const s = await api("/api/status");
    const pill = $("#statusPill");
    pill.classList.remove("loading");
    pill.classList.add("ok");
    $("#statusText").textContent =
      `yt-dlp ${s.yt_dlp_version || "ready"} • FFmpeg ${s.ffmpeg ? "ready" : "not found"}`;
  } catch (e) {
    $("#statusText").textContent = "System status unavailable";
  }
}

/* ------------------------------ analyze URL ------------------------------ */

function normalizeUrlInput() {
  let v = $("#urlInput").value.trim();
  if (v && !/^https?:\/\//i.test(v)) v = "https://" + v;
  return v;
}

async function analyze() {
  const url = normalizeUrlInput();
  if (!url) {
    toast("Paste a YouTube link first.", "error");
    $("#urlInput").focus();
    return;
  }
  setFetching(true);
  show($("#infoSkeleton"), true);
  show($("#infoBody"), false);
  show($("#infoSection"), true);
  $("#progressSection").classList.add("hidden");
  try {
    const info = await api("/api/info", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    state.info = info;
    state.selected = null;
    renderInfo(info);
    switchTab("video");
    toast("Video analyzed — pick a format.", "success");
  } catch (e) {
    show($("#infoSection"), false);
    toast(e.message, "error");
  } finally {
    setFetching(false);
  }
}

function renderInfo(info) {
  show($("#infoSkeleton"), false);
  show($("#infoBody"), true);

  $("#videoTitle").textContent = info.title;
  $("#videoChannel").textContent = info.channel || "";
  const views = fmtViews(info.view_count);
  $("#videoViews").textContent = views || "—";
  $("#videoDate").textContent = info.upload_date || "";
  const dur = fmtDuration(info.duration);
  $("#durationBadge").textContent = dur || (info.is_live ? "LIVE" : "");
  show($("#durationBadge"), !!dur || !!info.is_live);
  show($("#liveBadge"), !!info.is_live);
  show($("#ffmpegNote"), info.has_ffmpeg === false);

  const thumb = $("#thumbImg");
  if (info.thumbnail) {
    thumb.src = "/api/thumbnail?url=" + encodeURIComponent(info.thumbnail);
    thumb.style.display = "";
  } else {
    thumb.style.display = "none";
  }

  renderFormats(info);
  renderHistory();
}

/* ------------------------------ format selection -------------------------- */

function currentOptions() {
  if (!state.info) return [];
  return state.activeTab === "video" ? state.info.videos : state.info.audios;
}

function optionSummary(opt) {
  if (opt.kind === "video") {
    const parts = [`${(opt.ext || "mp4").toUpperCase()} ${opt.height || ""}p`];
    if (opt.fps && opt.fps >= 50) parts.push(opt.fps + "fps");
    if (opt.size) parts.push("~" + fmtBytes(opt.size));
    parts.push(opt.adaptive ? "video + audio merged" : "pre-merged");
    return parts.join(" • ");
  }
  const parts = [opt.label];
  if (opt.size) parts.push("~" + fmtBytes(opt.size));
  return parts.join(" • ");
}

function optionBadge(opt) {
  if (opt.kind === "video") {
    if (opt.height >= 2160) return "4K";
    if (opt.height >= 1440) return "QHD";
    if (opt.height >= 1080) return "FHD";
    if (opt.height >= 720) return "HD";
    return "";
  }
  return "";
}

function renderFormats(info) {
  const list = $("#formatList");
  const options = currentOptions();
  list.innerHTML = "";

  if (!options.length) {
    list.innerHTML = `<div class="empty-state">No ${state.activeTab === "video" ? "video" : "audio"} formats available for this video.</div>`;
    updateDownloadRow();
    return;
  }

  options.forEach((opt, idx) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "format-card";
    card.dataset.index = idx;
    const badge = optionBadge(opt);
    card.innerHTML = `
      ${idx === 0 && state.activeTab === "video" ? '<span class="fc-badge">Best</span>' : ""}
      <span class="fc-check">✓</span>
      <span class="fc-top">
        <span class="fc-ext">${escapeHtml(opt.kind === "video" ? opt.ext : opt.codec.toUpperCase())}</span>
        ${opt.kind === "video" && opt.height ? `<span class="fc-quality">${opt.height}p</span>` : ""}
      </span>
      <span class="fc-sub">${escapeHtml(optionSummary(opt))}</span>
    `;
    card.addEventListener("click", () => selectOption(idx));
    list.appendChild(card);
  });

  selectOption(0);
}

function selectOption(idx) {
  const options = currentOptions();
  state.selected = options[idx] || null;
  document.querySelectorAll(".format-card").forEach((el, i) => {
    el.classList.toggle("selected", i === idx);
  });
  updateDownloadRow();
}

function updateDownloadRow() {
  const opt = state.selected;
  const btn = $("#downloadBtn");
  if (!opt) {
    $("#selectedSummary").textContent = "No format selected";
    btn.disabled = true;
    return;
  }
  $("#selectedSummary").innerHTML =
    `<strong>${escapeHtml(opt.kind === "video" ? (opt.ext || "mp4").toUpperCase() : opt.codec.toUpperCase())}</strong>` +
    ` — ${escapeHtml(optionSummary(opt))}`;
  btn.disabled = false;
  $("#downloadBtnLabel").textContent = opt.kind === "video"
    ? "Download " + (opt.ext || "MP4").toUpperCase()
    : "Download " + opt.codec.toUpperCase();
}

function switchTab(tab) {
  state.activeTab = tab;
  $("#tabVideo").classList.toggle("active", tab === "video");
  $("#tabAudio").classList.toggle("active", tab === "audio");
  $("#tabVideo").setAttribute("aria-selected", tab === "video");
  $("#tabAudio").setAttribute("aria-selected", tab === "audio");
  renderFormats(state.info || { videos: [], audios: [] });
}

/* ------------------------------ download ---------------------------------- */

async function startDownload() {
  const opt = state.selected;
  if (!opt || !state.info) return;

  if (state.activeJobId) {
    toast("A download is already running. Please wait for it to finish.", "info");
    return;
  }

  state.lastJobPayload = {
    url: normalizeUrlInput(),
    format_id: opt.format_id || "",
    kind: opt.kind,
    codec: opt.codec || "",
    label: optionSummary(opt),
    ext: opt.ext || "",
    direct: !!opt.direct,
    thumbnail: state.info.thumbnail || "",
  };

  const btn = $("#downloadBtn");
  showBtnSpinner(btn, true);
  show($("#progressSection"), true);
  $("#progressSection").scrollIntoView({ behavior: "smooth", block: "nearest" });

  try {
    const res = await api("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state.lastJobPayload),
    });
    state.activeJobId = res.job_id;
    show($("#successPanel"), false);
    show($("#errorPanel"), false);
    $("#progressTitle").textContent = state.info.title;
    $("#progressFile").textContent = res.title || "";
    watchJob(res.job_id);
    renderHistory();
  } catch (e) {
    toast(e.message, "error");
    showBtnSpinner(btn, false);
  }
}

function watchJob(jobId) {
  clearInterval(state.jobTimer);
  const tick = async () => {
    try {
      const job = await api(`/api/job/${jobId}`);
      renderProgress(job);
      if (job.status === "complete") {
        clearInterval(state.jobTimer);
        state.jobTimer = null;
        finishJob(job);
      } else if (job.status === "error") {
        clearInterval(state.jobTimer);
        state.jobTimer = null;
        failJob(job);
      }
    } catch (e) {
      clearInterval(state.jobTimer);
      state.jobTimer = null;
      toast("Lost connection to the download job.", "error");
      showBtnSpinner($("#downloadBtn"), false);
    }
  };
  tick();
  state.jobTimer = setInterval(tick, 700);
}

function statusLabel(status) {
  return {
    pending: "Queued",
    queued: "Queued",
    downloading: "Downloading",
    processing: "Finalizing",
    complete: "Complete",
    error: "Failed",
  }[status] || status;
}

function renderProgress(job) {
  const pct = Math.max(0, Math.min(100, Number(job.progress) || 0));
  $("#progressBar").style.width = pct + "%";
  $("#statPct").textContent = pct.toFixed(1) + "%";
  $("#statSize").textContent = job.total
    ? `${fmtBytes(job.downloaded)} / ${fmtBytes(job.total)}`
    : (fmtBytes(job.downloaded) || "—");
  $("#statSpeed").textContent = fmtSpeed(job.speed);
  $("#statEta").textContent = fmtEta(job.eta);

  const chip = $("#progressStatus");
  chip.className = "status-chip " + job.status;
  chip.textContent = statusLabel(job.status);

  if (job.status === "processing") {
    $("#progressFile").textContent =
      (job.title || "") + " — merging streams / extracting audio, almost done…";
  }
}

function finishJob(job) {
  showBtnSpinner($("#downloadBtn"), false);
  state.activeJobId = null;

  const fileName = job.file_name ||
    (job.file_path ? job.file_path.split(/[\\/]/).pop() : "file");
  const size = fmtBytes(job.file_size || 0);

  show($("#successPanel"), true);
  show($("#errorPanel"), false);
  $("#successInfo").textContent = `${fileName} (${size}) saved to the downloads folder.`;
  const saveBtn = $("#saveFileBtn");
  saveBtn.href = `/api/files/${job.job_id}`;
  saveBtn.setAttribute("download", "");

  toast("Download complete!", "success");
  renderHistory();
  $("#progressSection").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function failJob(job) {
  showBtnSpinner($("#downloadBtn"), false);
  state.activeJobId = null;
  show($("#errorPanel"), true);
  show($("#successPanel"), false);
  $("#errorText").textContent = job.error || "An unknown error occurred.";
  toast("Download failed. See the error panel.", "error");
  renderHistory();
}

/* ------------------------------ history ----------------------------------- */

function kindLabel(kind) {
  return kind === "audio" ? "Audio" : "Video";
}

function statusChipClass(status) {
  return { pending: "pending", queued: "pending", downloading: "downloading",
           processing: "processing", complete: "complete", error: "error" }[status] || "pending";
}

async function renderHistory() {
  const list = $("#historyList");
  try {
    const data = await api("/api/history");
    const items = data.items || [];
    if (!items.length) {
      list.innerHTML = `
        <div class="empty-state">
          <svg viewBox="0 0 24 24" width="34" height="34" aria-hidden="true">
            <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.6" opacity=".5"/>
            <path d="M10 8.5v7l6-3.5z" fill="currentColor" opacity=".6"/>
          </svg>
          <p>No downloads yet.<br>Analyze a video above to get started.</p>
        </div>`;
      return;
    }
    list.innerHTML = items.map((it) => {
      const thumb = it.thumbnail
        ? `<img class="h-thumb" src="/api/thumbnail?url=${encodeURIComponent(it.thumbnail)}" alt="">`
        : `<span class="h-thumb-placeholder"><svg viewBox="0 0 24 24" width="22" height="22"><path d="M8 5.5v13l11-6.5z" fill="currentColor"/></svg></span>`;
      const size = it.file_size ? fmtBytes(it.file_size) : "—";
      const date = fmtDateTime(it.created_at);
      const err = it.error ? ` • ${escapeHtml(it.error)}` : "";
      const actions = [];
      if (it.status === "complete") {
        actions.push(`<a class="icon-btn" href="/api/files/${it.job_id}" download>
          <svg viewBox="0 0 24 24" width="14" height="14"><path d="M12 3v10m0 0l-4-4m4 4l4-4M4 19h16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
          Save</a>`);
      }
      if (it.url) {
        actions.push(`<button class="icon-btn" data-reanalyze="${escapeHtml(it.url)}" type="button" title="Analyze again">↺ Analyze</button>`);
      }
      actions.push(`<button class="icon-btn danger" data-delete="${it.id}" type="button" title="Remove from history">Delete</button>`);

      return `
        <div class="history-item" data-id="${it.id}">
          ${thumb}
          <div class="h-main">
            <div class="h-title" title="${escapeHtml(it.title)}">${escapeHtml(it.title)}</div>
            <div class="h-meta">
              <span>${kindLabel(it.kind)} • ${escapeHtml(it.format_label || "—")}</span>
              <span>${size}</span>
              <span>${date}</span>
              <span class="status-chip ${statusChipClass(it.status)}">${statusLabel(it.status)}</span>
              ${err ? `<span class="h-error">${err}</span>` : ""}
            </div>
          </div>
          <div class="h-actions">${actions.join("")}</div>
        </div>`;
    }).join("");
  } catch (e) {
    list.innerHTML = `<div class="history-empty">Could not load history: ${escapeHtml(e.message)}</div>`;
  }
}

/* ------------------------------ init -------------------------------------- */

function init() {
  loadStatus();
  renderHistory();

  $("#fetchBtn").addEventListener("click", analyze);
  $("#urlInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") analyze();
  });
  $("#pasteBtn").addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        $("#urlInput").value = text.trim();
        analyze();
      }
    } catch (e) {
      $("#urlInput").focus();
      toast("Clipboard access was blocked — paste with Ctrl+V.", "info");
    }
  });

  $("#tabVideo").addEventListener("click", () => switchTab("video"));
  $("#tabAudio").addEventListener("click", () => switchTab("audio"));

  $("#downloadBtn").addEventListener("click", startDownload);

  $("#retryBtn").addEventListener("click", () => {
    if (state.lastJobPayload && !state.activeJobId) {
      show($("#errorPanel"), false);
      show($("#progressSection"), true);
      startDownload();
    } else {
      analyze();
    }
  });

  $("#refreshHistoryBtn").addEventListener("click", () => {
    renderHistory();
    toast("History refreshed.", "info");
  });

  $("#clearHistoryBtn").addEventListener("click", async () => {
    if (!confirm("Delete all download history? (Downloaded files are kept.)")) return;
    try {
      await api("/api/history/clear", { method: "POST" });
      renderHistory();
      toast("History cleared.", "success");
    } catch (e) {
      toast(e.message, "error");
    }
  });

  $("#historyList").addEventListener("click", async (e) => {
    const delBtn = e.target.closest("[data-delete]");
    const reBtn = e.target.closest("[data-reanalyze]");
    if (delBtn) {
      try {
        await api(`/api/history/${delBtn.dataset.delete}`, { method: "DELETE" });
        renderHistory();
        toast("Record removed.", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    } else if (reBtn) {
      $("#urlInput").value = reBtn.dataset.reanalyze;
      $("#urlInput").focus();
      analyze();
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  });
}

document.addEventListener("DOMContentLoaded", init);
