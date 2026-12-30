"use strict";

(() => {
  const translations = {
    en: {
      brandAria: "Sniper home",
      workspace: "WORKSPACE",
      overview: "Overview",
      results: "Results",
      localMode: "Local mode",
      private: "PRIVATE",
      localOnly: "This device only",
      eyebrow: "RESULTS WORKSPACE",
      pageHeading: "Overview",
      subtitle: "Import an existing export to browse its results locally.",
      reset: "Reset view",
      privacyLabel: "Privacy notice",
      privacyTitle: "Your data stays local.",
      privacyBody: "The CLI scan runs first; its results are then displayed through this local server only. Imported files stay in your browser.",
      uploadTitle: "Import results file",
      uploadDescription: "Drop a file here or choose one from your device.",
      fileTypes: "Supported: JSON, CSV, and TXT · 5 MB maximum",
      chooseFile: "Choose file",
      summaryLabel: "Results summary",
      total: "RESULTS",
      totalCaption: "Entries in file",
      found: "Found",
      foundCaption: "Marked as found",
      notFound: "Not found",
      notFoundCaption: "Marked as not found",
      unknown: "Unknown",
      unknownCaption: "Could not be classified",
      defaultFileLabel: "Import a file or run Sniper with --webui / sniper -WU.",
      searchPlaceholder: "Search by site, URL, or username",
      filterLabel: "Status",
      allStatuses: "All statuses",
      websiteUrl: "WEBSITE / URL",
      username: "USERNAME",
      status: "STATUS",
      httpStatus: "HTTP STATUS",
      emptyTitle: "No results yet",
      emptyHint: "Import a JSON, CSV, or TXT export.",
      noMatches: "No entries match your search.",
      footer: "LOCAL RESULTS VIEWER",
      entry: "entry",
      entries: "entries",
      imported: "loaded locally",
      cliScan: "CLI scan · just completed",
      invalidCsv: "The CSV file contains no result entries.",
      missingUrl: "The CSV file is missing the 'url' column.",
      invalidJson: "The JSON file is invalid or corrupted.",
      jsonResults: "The JSON file must contain a results list.",
      invalidFileType: "Choose a JSON, CSV, or TXT file.",
      noValidRows: "No valid result entries were found in this file.",
      fileTooLarge: "The file exceeds the 5 MB size limit.",
    },
    de: {
      brandAria: "Sniper Startseite",
      workspace: "ARBEITSBEREICH",
      overview: "Übersicht",
      results: "Ergebnisse",
      localMode: "Lokaler Modus",
      private: "PRIVAT",
      localOnly: "Nur auf diesem Gerät",
      eyebrow: "ERGEBNIS-ARBEITSPLATZ",
      pageHeading: "Übersicht",
      subtitle: "Lade einen vorhandenen Export, um die Ergebnisse lokal zu durchsuchen.",
      reset: "Ansicht zurücksetzen",
      privacyLabel: "Datenschutzhinweis",
      privacyTitle: "Deine Daten bleiben lokal.",
      privacyBody: "Der CLI-Scan läuft zuerst; seine Ergebnisse werden anschließend nur über diesen lokalen Server angezeigt. Importierte Dateien bleiben im Browser.",
      uploadTitle: "Ergebnisdatei importieren",
      uploadDescription: "Ziehe eine Datei hierher oder wähle sie von deinem Gerät aus.",
      fileTypes: "Unterstützt: JSON, CSV und TXT · maximal 5 MB",
      chooseFile: "Datei auswählen",
      summaryLabel: "Ergebnisübersicht",
      total: "ERGEBNISSE",
      totalCaption: "Einträge in der Datei",
      found: "Treffer",
      foundCaption: "Als gefunden markiert",
      notFound: "Nicht gefunden",
      notFoundCaption: "Als nicht gefunden markiert",
      unknown: "Unbekannt",
      unknownCaption: "Nicht eindeutig klassifiziert",
      defaultFileLabel: "Importiere eine Datei oder starte Sniper mit --webui / sniper -WU.",
      searchPlaceholder: "Nach Website, URL oder Username suchen",
      filterLabel: "Status",
      allStatuses: "Alle Status",
      websiteUrl: "WEBSITE / URL",
      username: "USERNAME",
      status: "STATUS",
      httpStatus: "HTTP-STATUS",
      emptyTitle: "Noch keine Ergebnisse",
      emptyHint: "Importiere einen JSON-, CSV- oder TXT-Export.",
      noMatches: "Keine Einträge entsprechen deiner Suche.",
      footer: "LOKALE ERGEBNIS-ANSICHT",
      entry: "Eintrag",
      entries: "Einträge",
      imported: "lokal importiert",
      cliScan: "CLI-Scan · gerade abgeschlossen",
      invalidCsv: "Die CSV-Datei enthält keine Ergebniseinträge.",
      missingUrl: "In der CSV-Datei fehlt die Spalte „url“.",
      invalidJson: "Die JSON-Datei ist ungültig oder beschädigt.",
      jsonResults: "Die JSON-Datei muss eine Ergebnisliste enthalten.",
      invalidFileType: "Bitte wähle eine JSON-, CSV- oder TXT-Datei aus.",
      noValidRows: "In der Datei wurden keine gültigen Ergebniseinträge gefunden.",
      fileTooLarge: "Die Datei ist größer als das erlaubte Maximum von 5 MB.",
    },
  };

  const language = document.documentElement.lang === "de" ? "de" : "en";
  const text = translations[language];
  const MAX_FILE_SIZE = 5 * 1024 * 1024;
  const fileInput = document.getElementById("file-input");
  const uploadPanel = document.getElementById("upload-panel");
  const clearButton = document.getElementById("clear-button");
  const searchInput = document.getElementById("search-input");
  const statusFilter = document.getElementById("status-filter");
  const resultsBody = document.getElementById("results-body");
  const errorMessage = document.getElementById("error-message");
  const noMatches = document.getElementById("no-matches");
  let results = [];

  document.title = `Sniper · ${text.results}`;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = text[el.dataset.i18n];
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    el.placeholder = text[el.dataset.i18nPlaceholder];
  });
  document.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
    el.setAttribute("aria-label", text[el.dataset.i18nAriaLabel]);
  });

  function parseCsvLine(line) {
    const cells = [];
    let value = "";
    let quoted = false;
    for (let i = 0; i < line.length; i += 1) {
      const ch = line[i];
      if (ch === '"' && quoted && line[i + 1] === '"') {
        value += '"';
        i += 1;
      } else if (ch === '"') {
        quoted = !quoted;
      } else if (ch === "," && !quoted) {
        cells.push(value);
        value = "";
      } else {
        value += ch;
      }
    }
    cells.push(value);
    return cells;
  }

  function parseCsv(raw) {
    const lines = raw.replace(/^\uFEFF/, "").split(/\r?\n/).filter((l) => l.trim());
    if (lines.length < 2) throw new Error(text.invalidCsv);
    const headers = parseCsvLine(lines.shift()).map((h) => h.trim().toLowerCase());
    if (!headers.includes("url")) throw new Error(text.missingUrl);
    return lines.map((line) => {
      const values = parseCsvLine(line);
      return Object.fromEntries(headers.map((h, i) => [h, values[i] || ""]));
    });
  }

  function parseTxt(raw) {
    const entries = [];
    for (const line of raw.split(/\r?\n/)) {
      const match = line.trim().match(/^(true|false)\s+(https?:\/\/\S+)$/i);
      const field = window.SniperData.splitField(line);
      if (match) {
        entries.push({ found: match[1].toLowerCase(), url: match[2], data: {} });
      } else if (field && entries.length) {
        entries[entries.length - 1].data[field[0]] = field[1];
      }
    }
    return entries;
  }

  function normalizeResult(item) {
    if (!item || typeof item !== "object" || typeof item.url !== "string" || !item.url.trim()) return null;
    const verdict = String(item.verdict || "").toLowerCase();
    let status = "unknown";
    if (verdict === "found" || item.found === true || String(item.found).toLowerCase() === "true") {
      status = "found";
    } else if (verdict === "not_found" || item.found === false || String(item.found).toLowerCase() === "false") {
      status = "not_found";
    } else if (["found", "not_found", "unknown"].includes(String(item.status).toLowerCase())) {
      status = String(item.status).toLowerCase();
    }
    return {
      url: item.url.trim(),
      username: typeof item.username === "string" ? item.username : "",
      status,
      data: window.SniperData.read(item.data),
      httpStatus:
        item.httpStatus ??
        (["found", "not_found", "unknown"].includes(String(item.status).toLowerCase())
          ? ""
          : item.status ?? ""),
    };
  }

  function parseFile(name, raw) {
    const ext = name.split(".").pop().toLowerCase();
    let entries;
    if (ext === "json") {
      const parsed = JSON.parse(raw);
      entries = Array.isArray(parsed) ? parsed : parsed && Array.isArray(parsed.results) ? parsed.results : null;
      if (!entries) throw new Error(text.jsonResults);
    } else if (ext === "csv") {
      entries = parseCsv(raw);
    } else if (ext === "txt") {
      entries = parseTxt(raw);
    } else {
      throw new Error(text.invalidFileType);
    }
    const normalized = entries.map(normalizeResult).filter(Boolean);
    if (!normalized.length) throw new Error(text.noValidRows);
    return normalized;
  }

  function setError(message) {
    errorMessage.textContent = message;
    errorMessage.hidden = !message;
  }

  function makeCell(value, className) {
    const cell = document.createElement("td");
    if (className) cell.className = className;
    cell.textContent = value;
    return cell;
  }

  function render() {
    const query = searchInput.value.trim().toLowerCase();
    const selectedStatus = statusFilter.value;
    const visible = results.filter((r) => {
      const matchesQuery =
        r.url.toLowerCase().includes(query) ||
        r.username.toLowerCase().includes(query) ||
        Object.values(r.data).join(" ").toLowerCase().includes(query);
      return matchesQuery && (selectedStatus === "all" || r.status === selectedStatus);
    });
    resultsBody.replaceChildren();
    noMatches.hidden = visible.length > 0 || results.length === 0;
    document.getElementById("visible-count").textContent = `${visible.length} ${visible.length === 1 ? text.entry : text.entries}`;

    visible.forEach((r) => {
      const row = document.createElement("tr");
      const urlCell = document.createElement("td");
      urlCell.className = "url-cell";
      const link = document.createElement("a");
      link.href = r.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const host = document.createElement("span");
      host.className = "site-host";
      try {
        host.textContent = new URL(r.url).hostname;
      } catch {
        host.textContent = r.url;
      }
      const fullUrl = document.createElement("span");
      fullUrl.className = "site-url";
      fullUrl.textContent = r.url;
      link.append(host, fullUrl);
      urlCell.append(link, window.SniperData.list(r.data));
      row.append(urlCell);
      row.append(makeCell(r.username || "—"));

      const statusCell = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `status-pill status-${r.status}`;
      badge.textContent = { found: text.found, not_found: text.notFound, unknown: text.unknown }[r.status];
      statusCell.append(badge);
      row.append(statusCell);
      row.append(makeCell(r.httpStatus === "" || r.httpStatus === null ? "—" : String(r.httpStatus)));
      resultsBody.append(row);
    });
  }

  function showResults(nextResults, label) {
    results = nextResults.map(normalizeResult).filter(Boolean);
    searchInput.disabled = false;
    statusFilter.disabled = false;
    clearButton.disabled = false;
    document.getElementById("file-label").textContent = label;
    document.getElementById("total-count").textContent = String(results.length);
    document.getElementById("found-count").textContent = String(results.filter((i) => i.status === "found").length);
    document.getElementById("not-found-count").textContent = String(results.filter((i) => i.status === "not_found").length);
    document.getElementById("unknown-count").textContent = String(results.filter((i) => i.status === "unknown").length);
    render();
  }

  async function loadFile(file) {
    if (!file) return;
    setError("");
    if (file.size > MAX_FILE_SIZE) {
      setError(text.fileTooLarge);
      return;
    }
    try {
      const nextResults = parseFile(file.name, await file.text());
      searchInput.value = "";
      statusFilter.value = "all";
      showResults(nextResults, `${file.name} · ${text.imported}`);
    } catch (err) {
      setError(err instanceof SyntaxError ? text.invalidJson : err.message);
    } finally {
      fileInput.value = "";
    }
  }

  fileInput.addEventListener("change", () => loadFile(fileInput.files[0]));
  searchInput.addEventListener("input", render);
  statusFilter.addEventListener("change", render);
  clearButton.addEventListener("click", () => {
    results = [];
    searchInput.value = "";
    searchInput.disabled = true;
    statusFilter.value = "all";
    statusFilter.disabled = true;
    clearButton.disabled = true;
    document.getElementById("file-label").textContent = text.defaultFileLabel;
    document.getElementById("visible-count").textContent = `0 ${text.entries}`;
    for (const id of ["total-count", "found-count", "not-found-count", "unknown-count"]) {
      document.getElementById(id).textContent = "—";
    }
    setError("");
    noMatches.hidden = true;
    const emptyRow = document.createElement("tr");
    emptyRow.className = "empty-row";
    const emptyCell = document.createElement("td");
    emptyCell.colSpan = 4;
    for (const [tag, className, value] of [
      ["span", "empty-icon", "⌕"],
      ["strong", "", text.emptyTitle],
      ["span", "", text.emptyHint],
    ]) {
      const el = document.createElement(tag);
      if (className) el.className = className;
      el.textContent = value;
      emptyCell.append(el);
    }
    emptyRow.append(emptyCell);
    resultsBody.replaceChildren(emptyRow);
  });

  uploadPanel.addEventListener("dragover", (e) => {
    e.preventDefault();
    uploadPanel.classList.add("drag-over");
  });
  uploadPanel.addEventListener("dragleave", () => uploadPanel.classList.remove("drag-over"));
  uploadPanel.addEventListener("drop", (e) => {
    e.preventDefault();
    uploadPanel.classList.remove("drag-over");
    loadFile(e.dataTransfer.files[0]);
  });

  const initialResults = JSON.parse(document.getElementById("initial-results").textContent);
  if (initialResults.length) {
    showResults(initialResults, text.cliScan);
  } else {
    document.getElementById("visible-count").textContent = `0 ${text.entries}`;
  }
})();
