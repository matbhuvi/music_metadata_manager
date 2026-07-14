const enrichmentPanel = document.querySelector("#enrichmentPanel");
const scanJobIdInput = document.querySelector("#scanJobIdInput");
const analyzeButton = document.querySelector("#analyzeButton");
const loadJobIdInput = document.querySelector("#loadJobIdInput");
const loadJobButton = document.querySelector("#loadJobButton");
const enrichmentStatus = document.querySelector("#enrichmentStatus");
const enrichJobIdRow = document.querySelector("#enrichJobIdRow");
const enrichJobIdValue = document.querySelector("#enrichJobIdValue");
const enrichmentProgressPanel = document.querySelector("#enrichmentProgressPanel");
const enrichAlbumsAnalyzed = document.querySelector("#enrichAlbumsAnalyzed");
const enrichRecommendations = document.querySelector("#enrichRecommendations");
const enrichCurrentStage = document.querySelector("#enrichCurrentStage");
const enrichCurrentAlbum = document.querySelector("#enrichCurrentAlbum");
const enrichElapsedTime = document.querySelector("#enrichElapsedTime");
const enrichEtaTime = document.querySelector("#enrichEtaTime");
const enrichProgressFill = document.querySelector("#enrichProgressFill");
const enrichProgressPercent = document.querySelector("#enrichProgressPercent");

const enrichmentDashboard = document.querySelector("#enrichmentDashboard");
const currentScoreEl = document.querySelector("#currentScore");
const projectedScoreEl = document.querySelector("#projectedScore");
const improvementPercentEl = document.querySelector("#improvementPercent");
const albumFixesEl = document.querySelector("#albumFixes");
const composerFixesEl = document.querySelector("#composerFixes");
const yearFixesEl = document.querySelector("#yearFixes");
const labelFixesEl = document.querySelector("#labelFixes");
const artworkFixesEl = document.querySelector("#artworkFixes");
const artistFixesEl = document.querySelector("#artistFixes");
const duplicatesFoundEl = document.querySelector("#duplicatesFound");

const reviewButton = document.querySelector("#reviewButton");
const applySelectedButton = document.querySelector("#applySelectedButton");
const exportJsonLink = document.querySelector("#exportJsonLink");
const exportCsvLink = document.querySelector("#exportCsvLink");

const applyProgressPanel = document.querySelector("#applyProgressPanel");
const applyAppliedCount = document.querySelector("#applyAppliedCount");
const applyCurrentAlbum = document.querySelector("#applyCurrentAlbum");
const applyElapsedTime = document.querySelector("#applyElapsedTime");
const applyProgressFill = document.querySelector("#applyProgressFill");
const applyProgressPercent = document.querySelector("#applyProgressPercent");

const reviewSection = document.querySelector("#reviewSection");
const reviewGrid = document.querySelector("#reviewGrid");
const approveAllButton = document.querySelector("#approveAllButton");
const rejectAllButton = document.querySelector("#rejectAllButton");
const typeFilter = document.querySelector("#typeFilter");
const confidenceFilter = document.querySelector("#confidenceFilter");

const applyResultSection = document.querySelector("#applyResultSection");
const applyMeta = document.querySelector("#applyMeta");
const regeneratedReportEl = document.querySelector("#regeneratedReport");
const revertButton = document.querySelector("#revertButton");

let enrichmentJobId = null;
let enrichmentChanges = []; // flattened: {change_id, album_name, album_path, field, current_value, proposed_value, reason, source, confidence, approved}
let lastApplyId = null;
let expandedAlbums = new Set();

document.addEventListener("scan-complete", (event) => {
  scanJobIdInput.value = event.detail.jobId;
  enrichmentStatus.textContent = "Ready to analyze the latest scan report.";
});

analyzeButton.addEventListener("click", async () => {
  const scanJobId = scanJobIdInput.value.trim() || window.lastScanJobId;
  if (!scanJobId) {
    enrichmentStatus.textContent = "Run a scan first (or paste a Scan Job ID above), then analyze.";
    return;
  }
  analyzeButton.disabled = true;
  enrichmentStatus.textContent = "Starting enrichment analysis...";

  try {
    const response = await fetch("/api/enrichment/analyze", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({scan_job_id: scanJobId})
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Unable to start enrichment analysis.");
    beginTrackingEnrichmentJob(payload.job_id);
  } catch (error) {
    enrichmentStatus.textContent = error.message;
    analyzeButton.disabled = false;
  }
});

loadJobButton.addEventListener("click", () => {
  const jobId = loadJobIdInput.value.trim();
  if (!jobId) {
    enrichmentStatus.textContent = "Paste a previously completed Enrichment Job ID to load it.";
    return;
  }
  loadJobButton.disabled = true;
  enrichmentStatus.textContent = "Loading existing enrichment job...";
  beginTrackingEnrichmentJob(jobId);
});

function beginTrackingEnrichmentJob(jobId) {
  enrichmentJobId = jobId;
  enrichJobIdValue.textContent = jobId;
  enrichJobIdRow.classList.remove("hidden");
  enrichmentProgressPanel.classList.remove("hidden");
  enrichmentDashboard.classList.add("hidden");
  reviewSection.classList.add("hidden");
  renderEnrichmentProgress(null);
  pollEnrichmentJob(jobId);
}

function pollEnrichmentJob(jobId) {
  const timer = setInterval(async () => {
    const response = await fetch(`/api/enrichment/${jobId}`);
    const job = await response.json();

    if (!response.ok) {
      clearInterval(timer);
      analyzeButton.disabled = false;
      loadJobButton.disabled = false;
      enrichmentStatus.textContent = job.error || "Enrichment job not found.";
      return;
    }

    enrichmentStatus.textContent = job.message || job.status;
    renderEnrichmentProgress(job.progress);

    if (job.status === "complete") {
      clearInterval(timer);
      analyzeButton.disabled = false;
      loadJobButton.disabled = false;
      renderEnrichmentProgress(job.progress);
      renderDashboard(job.summary);
      enrichmentChanges = flattenResults(job.results);
      expandedAlbums = new Set();
      enrichmentDashboard.classList.remove("hidden");
      exportJsonLink.href = `/api/enrichment/export?job_id=${jobId}&format=json`;
      exportCsvLink.href = `/api/enrichment/export?job_id=${jobId}&format=csv`;
    }

    if (job.status === "error") {
      clearInterval(timer);
      analyzeButton.disabled = false;
      loadJobButton.disabled = false;
      enrichmentStatus.textContent = job.error || "Enrichment analysis failed.";
    }
  }, 1200);
}

function renderEnrichmentProgress(progress) {
  if (!progress) {
    enrichAlbumsAnalyzed.textContent = "0 / 0";
    enrichRecommendations.textContent = "0";
    enrichCurrentStage.textContent = "Preparing analysis...";
    enrichCurrentAlbum.textContent = "Preparing analysis...";
    enrichElapsedTime.textContent = "0 sec";
    enrichEtaTime.textContent = "Calculating...";
    enrichProgressFill.style.width = "0%";
    enrichProgressPercent.textContent = "0%";
    return;
  }

  enrichAlbumsAnalyzed.textContent = `${(progress.albums_analyzed || 0).toLocaleString()} / ${(progress.total_albums || 0).toLocaleString()}`;
  enrichRecommendations.textContent = (progress.recommendations_generated || 0).toLocaleString();
  enrichCurrentStage.textContent = progress.current_stage || "Preparing analysis";
  enrichCurrentAlbum.textContent = progress.current_album || "Preparing analysis";
  enrichElapsedTime.textContent = formatDuration(progress.elapsed_seconds);
  enrichEtaTime.textContent = progress.estimated_remaining_seconds === null || progress.estimated_remaining_seconds === undefined
    ? "Calculating..."
    : formatDuration(progress.estimated_remaining_seconds);
  const percent = Math.max(0, Math.min(100, progress.percent || 0));
  enrichProgressFill.style.width = `${percent}%`;
  enrichProgressPercent.textContent = `${percent.toFixed(1)}%`;
}

function renderDashboard(summary) {
  if (!summary) return;
  currentScoreEl.textContent = summary.current_score;
  projectedScoreEl.textContent = summary.projected_score;
  improvementPercentEl.textContent = `${summary.improvement_percent}%`;
  albumFixesEl.textContent = summary.album_fixes;
  composerFixesEl.textContent = summary.composer_fixes;
  yearFixesEl.textContent = summary.year_fixes;
  labelFixesEl.textContent = summary.label_fixes;
  artworkFixesEl.textContent = summary.artwork_fixes;
  artistFixesEl.textContent = summary.artist_fixes;
  duplicatesFoundEl.textContent = summary.duplicates_found;
}

function flattenResults(results) {
  const rows = [];
  for (const result of results || []) {
    for (const change of result.changes || []) {
      rows.push({...change, album_name: result.album_name, album_path: result.album_path, ui_approved: false});
    }
  }
  return rows;
}

reviewButton.addEventListener("click", () => {
  reviewSection.classList.remove("hidden");
  renderReviewGrid();
});

typeFilter.addEventListener("change", renderReviewGrid);
confidenceFilter.addEventListener("change", renderReviewGrid);

function filteredChanges() {
  const type = typeFilter.value;
  const minConfidence = Number(confidenceFilter.value || 0);
  return enrichmentChanges.filter(change => {
    if (type && change.field !== type) return false;
    if (change.confidence < minConfidence) return false;
    return true;
  });
}

function groupByAlbum(changes) {
  const groups = new Map();
  for (const change of changes) {
    if (!groups.has(change.album_path)) {
      groups.set(change.album_path, {album_path: change.album_path, album_name: change.album_name, changes: []});
    }
    groups.get(change.album_path).changes.push(change);
  }
  return [...groups.values()];
}

function renderArtworkImg(url) {
  const safeUrl = escapeHtml(url);
  return `
    <img class="artwork-thumb" src="${safeUrl}" alt="Artwork preview" loading="lazy"
      onerror="this.onerror=null;this.replaceWith(document.createTextNode(this.src));">
  `;
}

function renderValueCell(field, value) {
  if (!value) return "";
  if (field === "artwork" && /^https?:\/\//i.test(value)) {
    const safeUrl = escapeHtml(value);
    return `<a href="${safeUrl}" target="_blank" rel="noopener noreferrer">${renderArtworkImg(value)}</a>`;
  }
  return escapeHtml(value);
}

function renderGroupArtwork(group) {
  const artworkChange = group.changes.find(c => c.field === "artwork");
  const url = artworkChange && (artworkChange.proposed_value || artworkChange.current_value);
  if (url && /^https?:\/\//i.test(url)) {
    return renderArtworkImg(url);
  }
  return `<div class="artwork-thumb artwork-thumb--empty"></div>`;
}

function setGroupCheckboxState(checkbox, group) {
  const approvedCount = group.changes.filter(c => c.ui_approved).length;
  checkbox.checked = approvedCount === group.changes.length;
  checkbox.indeterminate = approvedCount > 0 && approvedCount < group.changes.length;
}

function renderReviewGrid() {
  const groups = groupByAlbum(filteredChanges());
  if (!groups.length) {
    reviewGrid.innerHTML = `<p class="empty">No recommendations match the current filters.</p>`;
    return;
  }
  reviewGrid.innerHTML = `
    <table class="review-table">
      <thead>
        <tr>
          <th>Type</th><th>Current Value</th><th>Suggested Value</th>
          <th>Reason</th><th>Source</th><th>Confidence</th><th>Approve</th>
        </tr>
      </thead>
      <tbody>
        ${groups.map(group => {
          const expanded = expandedAlbums.has(group.album_path);
          const albumPathAttr = escapeHtml(group.album_path);
          const detailRows = expanded ? group.changes.map(change => `
            <tr class="detail-row">
              <td>${escapeHtml(change.field)}</td>
              <td>${renderValueCell(change.field, change.current_value)}</td>
              <td>${renderValueCell(change.field, change.proposed_value)}</td>
              <td>${escapeHtml(change.reason)}</td>
              <td>${escapeHtml(change.source)}</td>
              <td><span class="confidence-badge">${(change.confidence * 100).toFixed(0)}%</span></td>
              <td><input type="checkbox" data-change-id="${change.change_id}" ${change.ui_approved ? "checked" : ""}></td>
            </tr>
          `).join("") : "";
          return `
            <tr class="album-group-row">
              <td colspan="7">
                <div class="album-group-header">
                  <button type="button" class="expand-toggle" data-album="${albumPathAttr}">${expanded ? "▾" : "▸"}</button>
                  <input type="checkbox" class="album-checkbox" data-album="${albumPathAttr}">
                  ${renderGroupArtwork(group)}
                  <span class="album-group-identity">
                    <span class="album-group-name">${escapeHtml(group.album_name || "(Unnamed album)")}</span>
                    <span class="album-group-path">${escapeHtml(group.album_path || "")}</span>
                  </span>
                  <span class="album-group-count">${group.changes.length} recommendation${group.changes.length === 1 ? "" : "s"}</span>
                </div>
              </td>
            </tr>
            ${detailRows}
          `;
        }).join("")}
      </tbody>
    </table>
  `;

  const groupsByPath = new Map(groups.map(group => [group.album_path, group]));
  const albumCheckboxByPath = new Map();

  reviewGrid.querySelectorAll(".album-checkbox").forEach(checkbox => {
    const group = groupsByPath.get(checkbox.dataset.album);
    if (!group) return;
    albumCheckboxByPath.set(checkbox.dataset.album, checkbox);
    setGroupCheckboxState(checkbox, group);
    checkbox.addEventListener("change", () => {
      group.changes.forEach(change => { change.ui_approved = checkbox.checked; });
      renderReviewGrid();
    });
  });

  reviewGrid.querySelectorAll(".expand-toggle").forEach(button => {
    button.addEventListener("click", () => {
      const albumPath = button.dataset.album;
      if (expandedAlbums.has(albumPath)) {
        expandedAlbums.delete(albumPath);
      } else {
        expandedAlbums.add(albumPath);
      }
      renderReviewGrid();
    });
  });

  reviewGrid.querySelectorAll("input[data-change-id]").forEach(checkbox => {
    checkbox.addEventListener("change", () => {
      const change = enrichmentChanges.find(c => c.change_id === checkbox.dataset.changeId);
      if (!change) return;
      change.ui_approved = checkbox.checked;
      const group = groupsByPath.get(change.album_path);
      const groupCheckbox = albumCheckboxByPath.get(change.album_path);
      if (group && groupCheckbox) setGroupCheckboxState(groupCheckbox, group);
    });
  });
}

approveAllButton.addEventListener("click", () => {
  filteredChanges().forEach(change => { change.ui_approved = true; });
  renderReviewGrid();
});

rejectAllButton.addEventListener("click", () => {
  filteredChanges().forEach(change => { change.ui_approved = false; });
  renderReviewGrid();
});

applySelectedButton.addEventListener("click", async () => {
  const changeIds = enrichmentChanges.filter(c => c.ui_approved).map(c => c.change_id);
  if (!changeIds.length) {
    enrichmentStatus.textContent = "Approve at least one recommendation before applying.";
    return;
  }
  applySelectedButton.disabled = true;
  enrichmentStatus.textContent = `Applying ${changeIds.length} approved change(s)...`;
  applyResultSection.classList.add("hidden");
  applyProgressPanel.classList.remove("hidden");
  renderApplyProgress({applied: 0, total: changeIds.length, current_album: ""});

  try {
    const response = await fetch("/api/enrichment/apply", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({job_id: enrichmentJobId, change_ids: changeIds})
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Unable to apply changes.");
    pollApplyJob(payload.apply_id);
  } catch (error) {
    enrichmentStatus.textContent = error.message;
    applySelectedButton.disabled = false;
    applyProgressPanel.classList.add("hidden");
  }
});

function renderApplyProgress(progress) {
  const total = progress?.total || 0;
  const applied = progress?.applied || 0;
  applyAppliedCount.textContent = `${applied} / ${total}`;
  applyCurrentAlbum.textContent = progress?.current_album || "Preparing...";
  const percent = total ? Math.max(0, Math.min(100, (applied / total) * 100)) : 0;
  applyProgressFill.style.width = `${percent}%`;
  applyProgressPercent.textContent = `${percent.toFixed(1)}%`;
}

function pollApplyJob(applyId) {
  const pollStart = Date.now();
  const timer = setInterval(async () => {
    applyElapsedTime.textContent = formatDuration((Date.now() - pollStart) / 1000);

    const response = await fetch(`/api/enrichment/apply/${applyId}`);
    const job = await response.json();

    if (!response.ok) {
      clearInterval(timer);
      applySelectedButton.disabled = false;
      applyProgressPanel.classList.add("hidden");
      enrichmentStatus.textContent = job.error || "Apply job not found.";
      return;
    }

    enrichmentStatus.textContent = job.message || job.status;
    renderApplyProgress(job.progress);

    if (job.status === "complete") {
      clearInterval(timer);
      applySelectedButton.disabled = false;
      applyProgressPanel.classList.add("hidden");

      lastApplyId = applyId;
      const artworkErrors = job.artwork_errors || [];
      const writeErrors = job.write_errors || [];
      const failureCount = artworkErrors.length + writeErrors.length;
      const errorNote = failureCount ? ` (${failureCount} write failure${failureCount > 1 ? "s" : ""} — see console)` : "";
      if (artworkErrors.length) console.warn("Artwork download failures:", artworkErrors);
      if (writeErrors.length) console.warn("Tag write failures:", writeErrors);
      enrichmentStatus.textContent = `Applied ${(job.applied_changes || []).length} change(s). Report regenerated.${errorNote}`;
      applyResultSection.classList.remove("hidden");
      revertButton.classList.remove("hidden");
      if (job.report) {
        applyMeta.textContent = `${job.report.root} | Regenerated ${job.report.generated_at} | Score ${job.report.summary.overall_metadata_score}/100`;
        renderReport(job.report, regeneratedReportEl);
      }
    }

    if (job.status === "error") {
      clearInterval(timer);
      applySelectedButton.disabled = false;
      applyProgressPanel.classList.add("hidden");
      enrichmentStatus.textContent = job.error || "Apply failed.";
    }
  }, 1200);
}

revertButton.addEventListener("click", async () => {
  if (!lastApplyId) return;
  revertButton.disabled = true;
  enrichmentStatus.textContent = "Reverting last applied changes...";

  try {
    const response = await fetch("/api/enrichment/revert", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({apply_id: lastApplyId})
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Unable to revert changes.");

    const revertErrors = payload.revert_errors || [];
    if (revertErrors.length) console.warn("Revert failures:", revertErrors);
    enrichmentStatus.textContent = `Reverted. Report regenerated.${revertErrors.length ? ` (${revertErrors.length} track(s) failed to restore — see console)` : ""}`;
    revertButton.classList.add("hidden");
    lastApplyId = null;
    if (payload.report) {
      applyMeta.textContent = `${payload.report.root} | Regenerated ${payload.report.generated_at} | Score ${payload.report.summary.overall_metadata_score}/100`;
      renderReport(payload.report, regeneratedReportEl);
    }
  } catch (error) {
    enrichmentStatus.textContent = error.message;
  } finally {
    revertButton.disabled = false;
  }
});
