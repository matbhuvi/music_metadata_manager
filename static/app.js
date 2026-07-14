const rootInput = document.querySelector("#rootPath");
const useCacheInput = document.querySelector("#useCache");
const calculateDrInput = document.querySelector("#calculateDr");
const workersInput = document.querySelector("#workers");
const duplicateModeInput = document.querySelector("#duplicateMode");
const scanButton = document.querySelector("#scanButton");
const statusEl = document.querySelector("#status");
const scanJobIdRow = document.querySelector("#scanJobIdRow");
const scanJobIdValue = document.querySelector("#scanJobIdValue");
const reportShell = document.querySelector("#reportShell");
const reportMeta = document.querySelector("#reportMeta");
const reportFiles = document.querySelector("#reportFiles");
const progressPanel = document.querySelector("#progressPanel");
const albumsProgress = document.querySelector("#albumsProgress");
const tracksProgress = document.querySelector("#tracksProgress");
const currentItem = document.querySelector("#currentItem");
const elapsedTime = document.querySelector("#elapsedTime");
const etaTime = document.querySelector("#etaTime");
const cacheStats = document.querySelector("#cacheStats");
const progressFill = document.querySelector("#progressFill");
const progressPercent = document.querySelector("#progressPercent");

const tabButtons = document.querySelectorAll(".tab-button");
tabButtons.forEach(button => {
  button.addEventListener("click", () => {
    tabButtons.forEach(other => {
      other.classList.toggle("active", other === button);
      other.setAttribute("aria-selected", other === button ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach(panel => {
      panel.classList.toggle("hidden", panel.id !== `tab-${button.dataset.tab}`);
    });
  });
});

scanButton.addEventListener("click", async () => {
  const root = rootInput.value.trim();
  if (!root) {
    statusEl.textContent = "Enter a music root folder first.";
    return;
  }
  scanButton.disabled = true;
  statusEl.textContent = "Starting scan...";
  progressPanel.classList.remove("hidden");
  renderProgress(null);
  reportShell.classList.add("hidden");

  try {
    const response = await fetch("/api/scan", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        root,
        use_cache: useCacheInput.checked,
        calculate_dr: calculateDrInput.checked,
        workers: Number(workersInput.value || 6),
        duplicate_mode: duplicateModeInput.value
      })
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Unable to start scan.");
    scanJobIdValue.textContent = payload.job_id;
    scanJobIdRow.classList.remove("hidden");
    pollJob(payload.job_id);
  } catch (error) {
    statusEl.textContent = error.message;
    scanButton.disabled = false;
  }
});

async function pollJob(jobId) {
  const timer = setInterval(async () => {
    const response = await fetch(`/api/scan/${jobId}`);
    const job = await response.json();
    statusEl.textContent = job.message || job.status;
    renderProgress(job.progress);

    if (job.status === "complete") {
      clearInterval(timer);
      scanButton.disabled = false;
      reportShell.classList.remove("hidden");
      reportMeta.textContent = `${job.report.root} | Generated ${job.report.generated_at} | ${job.report.duration_seconds}s`;
      reportFiles.innerHTML = `
        <span>HTML: ${escapeHtml(job.files.html)}</span>
        <span>JSON: ${escapeHtml(job.files.json)}</span>
      `;
      renderReport(job.report, document.querySelector("#report"));
      renderProgress(job.progress);

      window.lastScanJobId = jobId;
      window.lastScanReport = job.report;
      document.dispatchEvent(new CustomEvent("scan-complete", {detail: {jobId, report: job.report}}));
    }

    if (job.status === "error") {
      clearInterval(timer);
      scanButton.disabled = false;
      statusEl.textContent = job.error || "Scan failed.";
    }
  }, 1200);
}

function renderProgress(progress) {
  if (!progress) {
    albumsProgress.textContent = "0 / 0";
    tracksProgress.textContent = "0 / 0";
    currentItem.textContent = "Preparing scan...";
    elapsedTime.textContent = "0 sec";
    etaTime.textContent = "Calculating...";
    cacheStats.textContent = "0 reused / 0 processed";
    progressFill.style.width = "0%";
    progressPercent.textContent = "0%";
    return;
  }

  albumsProgress.textContent = `${progress.albums_processed.toLocaleString()} / ${progress.total_albums.toLocaleString()}`;
  tracksProgress.textContent = `${progress.tracks_processed.toLocaleString()} / ${progress.total_tracks.toLocaleString()}`;
  const album = progress.current_album || "Preparing scan";
  const track = progress.current_track ? ` : ${progress.current_track}` : "";
  currentItem.textContent = `${album}${track}`;
  elapsedTime.textContent = formatDuration(progress.elapsed_seconds);
  etaTime.textContent = progress.estimated_remaining_seconds === null ? "Calculating..." : formatDuration(progress.estimated_remaining_seconds);
  cacheStats.textContent = `${progress.cache_hits.toLocaleString()} reused / ${progress.cache_misses.toLocaleString()} processed`;
  if (progress.workers) {
    cacheStats.textContent += ` | ${progress.workers} workers`;
  }
  if (progress.duplicate_mode) {
    cacheStats.textContent += ` | ${progress.duplicate_mode} duplicates`;
  }
  const percent = Math.max(0, Math.min(100, progress.percent || 0));
  progressFill.style.width = `${percent}%`;
  progressPercent.textContent = `${percent.toFixed(1)}%`;
}

function formatDuration(totalSeconds) {
  const seconds = Math.max(0, Number(totalSeconds || 0));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const secs = Math.floor(seconds % 60);
  if (hours > 0) return `${hours} hr ${minutes} min`;
  if (minutes > 0) return `${minutes} min ${secs} sec`;
  return `${secs} sec`;
}
