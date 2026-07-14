document.addEventListener("DOMContentLoaded", () => {
  const embedded = document.querySelector("#report[data-report]");
  if (embedded) {
    const report = JSON.parse(atob(embedded.dataset.report));
    renderReport(report, embedded);
  }
});

function renderReport(report, target) {
  target.innerHTML = `
    ${summarySection(report)}
    ${completenessSection(report)}
    ${scoreSection(report)}
    ${missingSection(report)}
    ${trackErrorsSection(report)}
    ${indianMusicSection(report)}
    ${duplicateSection(report)}
    ${artworkSection(report)}
    ${yearSection(report)}
    ${appendixSection(report)}
  `;
}

function summarySection(report) {
  const rows = [
    ["Filesystem Files", report.inventory?.total_files ?? ""],
    ["Filesystem Folders", report.inventory?.total_folders ?? ""],
    ["Supported Audio Files", report.inventory?.supported_audio_files ?? ""],
    ["Detected Album Candidates", report.inventory?.album_candidates ?? ""],
    ["Total Albums", report.summary.total_albums],
    ["Total Tracks", report.summary.total_tracks],
    ["Albums with Cover Art", `${report.summary.albums_with_cover_art}%`],
    ["Albums with Composer", `${report.summary.albums_with_composer}%`],
    ["Albums with Label", `${report.summary.albums_with_label}%`],
    ["Albums with Release Year", `${report.summary.albums_with_release_year}%`],
    ["Albums with Dynamic Range", `${report.summary.albums_with_dynamic_range}%`],
    ["Overall Metadata Score", `${report.summary.overall_metadata_score}/100`]
  ];
  return section("Executive Summary", table(["Metric", "Value"], rows));
}

function completenessSection(report) {
  const inventory = report.inventory ? `
    <h3>Inventory by Extension</h3>
    ${table(["Extension", "Files"], report.inventory.supported_by_extension.map(([extension, count]) => [extension, count]))}
  ` : "";
  return section("Completeness Dashboard", inventory + table(
    ["Field", "Complete", "Missing"],
    report.completeness.map(row => [row.field, `${row.complete_percent}% (${row.complete})`, row.missing])
  ));
}

function scoreSection(report) {
  const best = table(["Score", "Album"], report.best_albums.slice(0, 10).map(a => [a.score, a.album]));
  const attention = table(["Score", "Album", "Missing"], report.attention_albums.slice(0, 25).map(a => [a.score, a.album, a.missing.join(", ")]));
  return section("Metadata Quality Score by Album", `<div class="two-col"><div><h3>Best Albums</h3>${best}</div><div><h3>Albums Requiring Attention</h3>${attention}</div></div>`);
}

function missingSection(report) {
  return section("Missing Metadata", `
    <div class="three-col">
      <div><h3>Missing Composer</h3>${table(["Album", "Year"], report.missing.composer.map(a => [a.album, a.year || ""]))}</div>
      <div><h3>Missing Label</h3>${table(["Album", "Year"], report.missing.label.map(a => [a.album, a.year || ""]))}</div>
      <div><h3>Missing Artwork</h3>${table(["Album", "Resolution"], report.missing.artwork.map(a => [a.album, a.resolution]))}</div>
    </div>
  `);
}

function indianMusicSection(report) {
  const languages = table(["Language", "Albums"], report.language_counts.map(([language, count]) => [language, count]));
  const composers = table(["Composer", "Albums"], report.composer_counts.map(([composer, count]) => [composer, count]));
  return section("Indian Music-Specific Analysis", `<div class="two-col"><div><h3>By Language</h3>${languages}</div><div><h3>By Composer</h3>${composers}</div></div>`);
}

function trackErrorsSection(report) {
  const rows = report.track_errors || [];
  return section("Files With Read Errors", table(
    ["Album", "Track", "Error", "Path"],
    rows.map(row => [escapeHtml(row.album), escapeHtml(row.track), escapeHtml(row.error), escapeHtml(row.path)])
  ));
}

function duplicateSection(report) {
  const albumRows = report.duplicates.album_duplicates.map(d => [d.album, d.duplicate_count, d.items.map(i => i.path).join("<br>")]);
  const checksumRows = report.duplicates.checksum_duplicates.map(d => [shortHash(d.checksum), d.items.length, d.items.map(i => `${escapeHtml(i.album)} - ${escapeHtml(i.track)}`).join("<br>")]);
  return section("Duplicate Detection", `
    <h3>Same Album + Year + Track List</h3>
    ${table(["Album", "Duplicate Count", "Locations"], albumRows)}
    <h3>Identical File Checksums</h3>
    ${table(["Checksum", "Count", "Tracks"], checksumRows)}
  `);
}

function artworkSection(report) {
  return section("Artwork Quality Report", table(["Resolution", "Albums"], report.artwork_quality.map(a => [a.resolution, a.albums])));
}

function yearSection(report) {
  return section("Year Distribution", table(["Decade", "Albums"], report.year_distribution.map(a => [a.decade, a.albums])));
}

function appendixSection(report) {
  return section("Detailed Album Appendix", table(
    ["Album", "Language", "Composer", "Year", "Label", "Art Size", "DR", "Score"],
    report.albums.map(a => [a.album, a.language, a.composer || "", a.year || "", a.label || "", `${a.artwork.width || "None"}${a.artwork.width ? "x" + a.artwork.height : ""}`, a.dynamic_range || "", a.score])
  ));
}

function section(title, body) {
  return `<section class="report-section"><h2>${title}</h2>${body}</section>`;
}

function table(headers, rows) {
  if (!rows.length) return `<p class="empty">No rows.</p>`;
  return `<div class="table-wrap"><table><thead><tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map(row => `<tr>${row.map(cell => `<td>${cell ?? ""}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function shortHash(value) {
  return value.slice(0, 12);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, char => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;"
  })[char]);
}
