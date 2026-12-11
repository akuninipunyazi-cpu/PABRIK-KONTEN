/**
 * Installable Google Sheets edit trigger for the Phase 1 intake contract.
 *
 * Configure Script Properties:
 *   PABRIK_API_URL = https://your-api-host/webhooks/ideas
 *   PABRIK_WEBHOOK_SECRET = the same value as backend WEBHOOK_SECRET
 */
function installPhase1EditTrigger() {
  ScriptApp.requireScopes(ScriptApp.AuthMode.FULL, [
    "https://www.googleapis.com/auth/script.scriptapp",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/script.external_request",
    "https://www.googleapis.com/auth/userinfo.email"
  ]);
  const spreadsheet = SpreadsheetApp.getActive();
  PropertiesService.getScriptProperties().setProperty(
    "PABRIK_SPREADSHEET_ID",
    spreadsheet.getId()
  );
  const handler = "handleReadyIdeaEdit";
  const triggers = ScriptApp.getProjectTriggers().filter(function (trigger) {
    return (
      trigger.getHandlerFunction() === handler &&
      trigger.getEventType() === ScriptApp.EventType.ON_EDIT
    );
  });

  if (triggers.length === 0) {
    ScriptApp.newTrigger(handler).forSpreadsheet(spreadsheet).onEdit().create();
  } else if (triggers.length > 1) {
    throw new Error("Duplicate Phase 1 edit triggers exist; remove duplicates in Apps Script.");
  }

  const syncHandler = "syncPendingIdeaStatuses";
  const syncTriggers = ScriptApp.getProjectTriggers().filter(function (trigger) {
    return (
      trigger.getHandlerFunction() === syncHandler &&
      trigger.getEventType() === ScriptApp.EventType.CLOCK
    );
  });
  if (syncTriggers.length > 1) {
    throw new Error("Duplicate status sync triggers exist; remove duplicates in Apps Script.");
  }
  if (syncTriggers.length === 0) {
    ScriptApp.newTrigger(syncHandler).timeBased().everyMinutes(1).create();
  }
  return triggers.length === 0 || syncTriggers.length === 0
    ? "Installable edit and status sync triggers created."
    : "Installable edit and status sync triggers are ready.";
}

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu("Pabrik Konten")
    .addItem("Hubungkan akun TikTok", "connectTikTokAccount")
    .addItem("Segarkan Dashboard Analytics", "refreshAnalyticsDashboard")
    .addItem("Jalankan Learning Engine", "startLearningRunFromSheet")
    .addItem("Segarkan Learning Insights & Rekomendasi", "refreshLearningRecommendations")
    .addItem("Ulangi Keputusan Learning yang Gagal", "retryLearningRecommendationDecisions")
    .addToUi();
}

function startLearningRunFromSheet() {
  const properties = PropertiesService.getScriptProperties();
  const apiUrl = properties.getProperty("PABRIK_API_URL");
  const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
  if (!apiUrl || !webhookSecret || !apiUrl.toLowerCase().startsWith("https://")) {
    SpreadsheetApp.getUi().alert("Konfigurasi Pabrik Konten belum lengkap.");
    return;
  }
  const basePattern = /\/webhooks\/ideas\/?$/i;
  if (!basePattern.test(apiUrl)) {
    SpreadsheetApp.getUi().alert("PABRIK_API_URL harus mengarah ke /webhooks/ideas.");
    return;
  }
  const response = UrlFetchApp.fetch(apiUrl.replace(basePattern, "/webhooks/learning/runs"), {
    method: "post",
    contentType: "application/json",
    headers: {"X-Webhook-Secret": webhookSecret},
    payload: JSON.stringify({idempotency_key: "sheets-manual:" + Utilities.getUuid()}),
    muteHttpExceptions: true
  });
  if (response.getResponseCode() !== 202 && response.getResponseCode() !== 200) {
    SpreadsheetApp.getUi().alert("Learning run gagal dibuat (HTTP " + response.getResponseCode() + ").");
    return;
  }
  const run = JSON.parse(response.getContentText());
  SpreadsheetApp.getUi().alert("Learning run " + run.id + " berstatus " + run.status + ".");
}

function refreshLearningRecommendations() {
  const properties = PropertiesService.getScriptProperties();
  const spreadsheetId = properties.getProperty("PABRIK_SPREADSHEET_ID");
  const apiUrl = properties.getProperty("PABRIK_API_URL");
  const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
  if (!spreadsheetId || !apiUrl || !webhookSecret || !apiUrl.toLowerCase().startsWith("https://")) {
    SpreadsheetApp.getUi().alert("Konfigurasi Pabrik Konten belum lengkap.");
    return;
  }
  const spreadsheet = SpreadsheetApp.openById(spreadsheetId);
  const insightsSuccess = syncLearningInsights_(spreadsheet, apiUrl, webhookSecret);
  const recommendationsSuccess = syncLearningRecommendations_(spreadsheet, apiUrl, webhookSecret);
  const success = insightsSuccess && recommendationsSuccess;
  SpreadsheetApp.getUi().alert(
    success ? "Learning Insights dan antrian rekomendasi berhasil diperbarui." :
      "Data Learning belum dapat diperbarui; periksa koneksi backend."
  );
}

function syncLearningInsights_(spreadsheet, apiUrl, webhookSecret) {
  const basePattern = /\/webhooks\/ideas\/?$/i;
  if (!basePattern.test(apiUrl)) return false;
  const response = UrlFetchApp.fetch(
    apiUrl.replace(basePattern, "/webhooks/learning/insights?limit=2000"),
    {method: "get", headers: {"X-Webhook-Secret": webhookSecret}, muteHttpExceptions: true}
  );
  if (response.getResponseCode() !== 200) return false;
  const result = JSON.parse(response.getContentText());
  const sheetName = "Learning Insights";
  let sheet = spreadsheet.getSheetByName(sheetName);
  if (!sheet) sheet = spreadsheet.insertSheet(sheetName);
  const headers = [
    "Insight ID", "Run ID", "Created At", "Analysis Period", "Platform", "Category",
    "Insight Type", "Insight", "Confidence", "Recommendation", "Evidence JSON",
    "Source Publication IDs"
  ];
  const rows = [headers];
  (result.insights || []).forEach(function (item) {
    rows.push([
      item.id, item.run_id, item.created_at, item.analysis_period, item.platform,
      safeSheetText_(item.category || ""), item.insight_type, safeSheetText_(item.insight || ""),
      item.confidence == null ? "" : item.confidence, safeSheetText_(item.recommendation || ""),
      JSON.stringify(item.evidence_json || {}),
      JSON.stringify(item.source_publication_ids || [])
    ]);
  });
  sheet.clearContents();
  sheet.getRange(1, 1, rows.length, headers.length).setValues(rows);
  sheet.setFrozenRows(1);
  sheet.getRange(1, 1, 1, headers.length).setFontWeight("bold");
  sheet.autoResizeColumns(1, headers.length);
  return true;
}

function syncLearningRecommendations_(spreadsheet, apiUrl, webhookSecret) {
  const basePattern = /\/webhooks\/ideas\/?$/i;
  if (!basePattern.test(apiUrl)) return false;
  const response = UrlFetchApp.fetch(
    apiUrl.replace(basePattern, "/webhooks/learning/recommendations?decision=PENDING_REVIEW&limit=500"),
    {method: "get", headers: {"X-Webhook-Secret": webhookSecret}, muteHttpExceptions: true}
  );
  if (response.getResponseCode() !== 200) return false;
  const result = JSON.parse(response.getContentText());
  const sheetName = "Learning Recommendations";
  let sheet = spreadsheet.getSheetByName(sheetName);
  if (!sheet) sheet = spreadsheet.insertSheet(sheetName);

  const existing = {};
  if (sheet.getLastRow() > 1) {
    const oldHeaders = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
    if (oldHeaders["Recommendation ID"]) {
      const oldRows = sheet.getRange(2, 1, sheet.getLastRow() - 1, sheet.getLastColumn()).getValues();
      oldRows.forEach(function (row) {
        const id = String(row[oldHeaders["Recommendation ID"] - 1] || "").trim();
        if (id) existing[id] = {row: row, columns: oldHeaders};
      });
    }
  }

  const headers = [
    "Recommendation ID", "Run ID", "Created At", "Platform", "Category", "Format",
    "Suggested Idea", "Target Audience", "Domain Knowledge", "Rationale", "Evidence JSON",
    "Sample Size", "Analysis Period", "Model/Rule Version", "Confidence", "Caveats",
    "Decision", "Reviewer", "Reason", "Reviewed At", "Resulting Content ID", "Processing Status"
  ];
  const rows = [headers];
  (result.recommendations || []).forEach(function (item) {
    const row = [
      item.id, item.run_id, item.created_at, item.platform, safeSheetText_(item.category),
      safeSheetText_(item.content_format || ""), safeSheetText_(item.suggested_idea),
      safeSheetText_(item.target_audience), "", safeSheetText_(item.rationale),
      JSON.stringify(item.evidence_json || {}), item.sample_size, item.analysis_period,
      item.model_version, item.confidence == null ? "" : item.confidence, item.caveats,
      "PENDING_REVIEW", item.reviewer || "", item.rejection_reason || "",
      item.reviewed_at || "", item.content_id || "", "PENDING_REVIEW"
    ];
    const prior = existing[item.id];
    if (prior) {
      ["Category", "Suggested Idea", "Target Audience", "Domain Knowledge", "Decision", "Reviewer", "Reason", "Processing Status"].forEach(function (name) {
        const oldColumn = prior.columns[name];
        const newColumn = headers.indexOf(name);
        if (oldColumn && prior.row[oldColumn - 1] !== "") {
          row[newColumn] = ["Category", "Suggested Idea", "Target Audience", "Domain Knowledge"].indexOf(name) !== -1
            ? safeSheetText_(prior.row[oldColumn - 1])
            : prior.row[oldColumn - 1];
        }
      });
    }
    rows.push(row);
  });

  sheet.clearContents();
  sheet.getRange(1, 1, rows.length, headers.length).setValues(rows);
  sheet.setFrozenRows(1);
  sheet.getRange(1, 1, 1, headers.length).setFontWeight("bold");
  if (rows.length > 1) {
    const decisionColumn = headers.indexOf("Decision") + 1;
    const validation = SpreadsheetApp.newDataValidation()
      .requireValueInList(["PENDING_REVIEW", "ACCEPTED", "REJECTED"], true)
      .setAllowInvalid(false)
      .build();
    sheet.getRange(2, decisionColumn, rows.length - 1, 1).setDataValidation(validation);
  }
  sheet.autoResizeColumns(1, headers.length);
  return true;
}

function retryLearningRecommendationDecisions() {
  const properties = PropertiesService.getScriptProperties();
  const spreadsheetId = properties.getProperty("PABRIK_SPREADSHEET_ID");
  const apiUrl = properties.getProperty("PABRIK_API_URL");
  const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
  if (!spreadsheetId || !apiUrl || !webhookSecret || !apiUrl.toLowerCase().startsWith("https://")) {
    SpreadsheetApp.getUi().alert("Konfigurasi Pabrik Konten belum lengkap.");
    return;
  }
  const sheet = SpreadsheetApp.openById(spreadsheetId).getSheetByName("Learning Recommendations");
  if (!sheet || sheet.getLastRow() < 2) return;
  const columns = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
  let retried = 0;
  for (let row = 2; row <= sheet.getLastRow(); row += 1) {
    const decision = String(sheet.getRange(row, columns.Decision).getDisplayValue()).trim();
    const processing = String(sheet.getRange(row, columns["Processing Status"]).getDisplayValue()).trim();
    if (["ACCEPTED", "REJECTED"].indexOf(decision) !== -1 && processing.indexOf("ERROR") === 0) {
      if (submitLearningRecommendationDecision_(sheet, row, apiUrl, webhookSecret)) retried += 1;
    }
  }
  SpreadsheetApp.getUi().alert("Keputusan Learning dicoba ulang: " + retried + ".");
}

function handleLearningRecommendationEdit_(event) {
  const sheet = event.range.getSheet();
  const row = event.range.getRow();
  if (row < 2) return;
  const headers = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
  if (!headers.Decision || event.range.getColumn() !== headers.Decision) return;
  const decision = String(sheet.getRange(row, headers.Decision).getDisplayValue()).trim();
  if (["ACCEPTED", "REJECTED"].indexOf(decision) === -1) return;

  const properties = PropertiesService.getScriptProperties();
  const apiUrl = properties.getProperty("PABRIK_API_URL");
  const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
  if (!apiUrl || !webhookSecret || !apiUrl.toLowerCase().startsWith("https://")) {
    sheet.getRange(row, headers["Processing Status"]).setValue("ERROR: webhook configuration is missing");
    return;
  }
  submitLearningRecommendationDecision_(sheet, row, apiUrl, webhookSecret);
}

function submitLearningRecommendationDecision_(sheet, row, apiUrl, webhookSecret) {
  const lock = LockService.getDocumentLock();
  if (!lock.tryLock(5000)) return false;
  try {
    const headers = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
    const value = function (name) {
      return headers[name] ? String(sheet.getRange(row, headers[name]).getDisplayValue()).trim() : "";
    };
    const recommendationId = value("Recommendation ID");
    const decision = value("Decision");
    if (!recommendationId || ["ACCEPTED", "REJECTED"].indexOf(decision) === -1) return false;
    const spreadsheetId = PropertiesService.getScriptProperties().getProperty("PABRIK_SPREADSHEET_ID");
    const reviewer = Session.getActiveUser().getEmail();
    if (!reviewer) {
      sheet.getRange(row, headers["Processing Status"]).setValue("ERROR: reviewer identity unavailable");
      return false;
    }
    const body = {
      decision: decision,
      reviewer: reviewer,
      reason: value("Reason") || null
    };
    if (decision === "ACCEPTED") {
      body.spreadsheet_id = spreadsheetId;
      body.sheet_id = sheet.getSheetId();
      body.row_id = row;
      body.idea = value("Suggested Idea");
      body.category = value("Category");
      body.target_audience = value("Target Audience");
      body.domain_knowledge = value("Domain Knowledge") || null;
    }
    const basePattern = /\/webhooks\/ideas\/?$/i;
    if (!basePattern.test(apiUrl)) {
      sheet.getRange(row, headers["Processing Status"]).setValue("ERROR: invalid PABRIK_API_URL");
      return false;
    }
    const endpoint = apiUrl.replace(
      basePattern,
      "/webhooks/learning/recommendations/" + encodeURIComponent(recommendationId) + "/decision"
    );
    const response = UrlFetchApp.fetch(endpoint, {
      method: "post",
      contentType: "application/json",
      headers: {"X-Webhook-Secret": webhookSecret},
      payload: JSON.stringify(body),
      muteHttpExceptions: true
    });
    const code = response.getResponseCode();
    if (code !== 200) {
      sheet.getRange(row, headers["Processing Status"]).setValue("ERROR: HTTP " + code);
      return false;
    }
    const result = JSON.parse(response.getContentText());
    sheet.getRange(row, headers["Decision"]).setValue(result.decision);
    sheet.getRange(row, headers["Reviewed At"]).setValue(result.reviewed_at || new Date().toISOString());
    sheet.getRange(row, headers["Resulting Content ID"]).setValue(result.content_id || "");
    sheet.getRange(row, headers["Processing Status"]).setValue(
      result.idempotent ? "COMPLETED_IDEMPOTENT" : result.decision
    );
    return true;
  } catch (error) {
    const headers = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
    sheet.getRange(row, headers["Processing Status"]).setValue("ERROR: request failed");
    return false;
  } finally {
    lock.releaseLock();
  }
}

function refreshAnalyticsDashboard() {
  const properties = PropertiesService.getScriptProperties();
  const spreadsheetId = properties.getProperty("PABRIK_SPREADSHEET_ID");
  const apiUrl = properties.getProperty("PABRIK_API_URL");
  const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
  if (!spreadsheetId || !apiUrl || !webhookSecret || !apiUrl.toLowerCase().startsWith("https://")) {
    SpreadsheetApp.getUi().alert("Konfigurasi Pabrik Konten belum lengkap.");
    return;
  }
  const result = syncAnalyticsDashboard_(
    SpreadsheetApp.openById(spreadsheetId), apiUrl, webhookSecret
  );
  SpreadsheetApp.getUi().alert(result ? "Dashboard Analytics berhasil diperbarui." : "Dashboard Analytics belum dapat diperbarui; periksa koneksi backend.");
}

function syncAnalyticsDashboard_(spreadsheet, apiUrl, webhookSecret) {
  const basePattern = /\/webhooks\/ideas\/?$/i;
  if (!basePattern.test(apiUrl)) return false;
  const options = {
    method: "get",
    headers: {"X-Webhook-Secret": webhookSecret},
    muteHttpExceptions: true
  };
  const dashboardResponse = UrlFetchApp.fetch(
    apiUrl.replace(basePattern, "/webhooks/analytics/dashboard"), options
  );
  if (dashboardResponse.getResponseCode() !== 200) return false;
  const detailResponse = UrlFetchApp.fetch(
    apiUrl.replace(basePattern, "/webhooks/analytics/details?limit=2000"), options
  );
  if (detailResponse.getResponseCode() !== 200) return false;
  const dashboard = JSON.parse(dashboardResponse.getContentText());
  const detail = JSON.parse(detailResponse.getContentText());
  writeAnalyticsDashboardSheet_(spreadsheet, dashboard);
  writeAnalyticsDetailSheet_(spreadsheet, detail.items || []);
  return true;
}

function writeAnalyticsDashboardSheet_(spreadsheet, data) {
  let sheet = spreadsheet.getSheetByName("Analytics Dashboard");
  if (!sheet) sheet = spreadsheet.insertSheet("Analytics Dashboard");
  sheet.clearContents();
  const rows = [
    ["PABRIK KONTEN — ANALYTICS DASHBOARD"],
    ["Diperbarui", data.generated_at || ""],
    [],
    ["RINGKASAN"], ["Metrik", "Nilai", "Keterangan"],
    ["Publikasi", data.summary.published_count, "Jumlah publication record berstatus PUBLISHED"],
    ["Total views", data.summary.views_total == null ? "—" : data.summary.views_total, "Snapshot terbaru per publikasi; hanya nilai yang tersedia"],
    ["Publikasi dengan views", data.summary.views_publications_available, ""],
    ["Total engagement", data.summary.engagement_total == null ? "—" : data.summary.engagement_total, "Hanya publikasi dengan likes, comments, dan shares lengkap"],
    ["Publikasi dengan engagement", data.summary.engagement_publications_available, ""],
    ["Rata-rata engagement rate internal", data.summary.engagement_rate_internal_average == null ? "—" : data.summary.engagement_rate_internal_average, "Rumus internal; bukan angka resmi platform"],
    [], ["PER PLATFORM"], ["Platform", "Publikasi", "Views", "Publikasi dengan views", "Engagement", "Publikasi dengan engagement"]
  ];
  (data.per_platform || []).forEach(function (item) {
    rows.push([item.platform, item.publications, item.views == null ? "—" : item.views, item.views_available, item.engagement == null ? "—" : item.engagement, item.engagement_available]);
  });
  rows.push([], ["PER KATEGORI"], ["Kategori", "Publikasi", "Views", "Publikasi dengan views", "Engagement", "Publikasi dengan engagement"]);
  (data.by_category || []).forEach(function (item) {
    rows.push([item.category, item.publications, item.views == null ? "—" : item.views, item.views_available, item.engagement == null ? "—" : item.engagement, item.engagement_available]);
  });
  rows.push([], ["TREN PER TAHAP SNAPSHOT"], ["Tahap", "Publikasi tersnapshot", "Total views", "Publikasi dengan views"]);
  (data.snapshot_trends || []).forEach(function (item) {
    rows.push([item.stage, item.publications, item.views == null ? "—" : item.views, item.views_available]);
  });
  rows.push([], ["TOP CONTENT BERDASARKAN VIEWS"], ["Content ID", "Platform", "Kategori", "Views", "Engagement Rate (internal)"]);
  (data.top_by_views || []).forEach(function (item) {
    rows.push([item.content_id, item.platform, item.category || "", item.views, item.engagement_rate_internal == null ? "—" : item.engagement_rate_internal]);
  });
  rows.push([], ["TOP CONTENT BERDASARKAN ENGAGEMENT RATE INTERNAL"], ["Content ID", "Platform", "Kategori", "Views", "Engagement Rate (internal)"]);
  (data.top_by_engagement_rate_internal || []).forEach(function (item) {
    rows.push([item.content_id, item.platform, item.category || "", item.views == null ? "—" : item.views, item.engagement_rate_internal]);
  });
  sheet.getRange(1, 1, rows.length, Math.max.apply(null, rows.map(function (row) { return row.length; })))
    .setValues(rows.map(function (row) {
      while (row.length < 6) row.push("");
      return row;
    }));
  sheet.setFrozenRows(1);
  sheet.getRange(1, 1, rows.length, 1).setFontWeight("bold");
  sheet.autoResizeColumns(1, 6);
}

function writeAnalyticsDetailSheet_(spreadsheet, items) {
  let sheet = spreadsheet.getSheetByName("Analytics Detail");
  if (!sheet) sheet = spreadsheet.insertSheet("Analytics Detail");
  const headers = [
    "Content ID", "Publication ID", "Platform", "Category", "Format", "Duration (sec)",
    "Platform Post ID", "Publication URL", "Published At", "Snapshot Stage", "Scheduled For",
    "Captured At", "Collection Status", "Views", "Likes",
    "Comments", "Shares", "Saves", "Watch Time (ms)", "Average Watch Time (ms)",
    "Engagement Rate (internal)", "Audience Retention", "Provider", "Provider Fields",
    "Metric Definitions", "Attempts", "Last Error Code"
  ];
  const rows = [headers];
  (items || []).forEach(function (item) {
    rows.push([
      item.content_id, item.publication_id, item.platform, item.category || "",
      item.format || "", item.duration_seconds == null ? "—" : item.duration_seconds,
      item.platform_post_id || "", item.publication_url || "", item.published_at || "",
      item.snapshot_stage, item.scheduled_for || "", item.captured_at || "", item.status,
      item.views == null ? "—" : item.views, item.likes == null ? "—" : item.likes,
      item.comments == null ? "—" : item.comments, item.shares == null ? "—" : item.shares,
      item.saves == null ? "—" : item.saves, item.watch_time_ms == null ? "—" : item.watch_time_ms,
      item.average_watch_time_ms == null ? "—" : item.average_watch_time_ms,
      item.engagement_rate_internal == null ? "—" : item.engagement_rate_internal,
      item.audience_retention == null ? "—" : JSON.stringify(item.audience_retention),
      item.provider || "", item.provider_fields || "",
      JSON.stringify(item.metric_definitions || {}), item.attempt_count || 0,
      item.last_error_code || ""
    ]);
  });
  sheet.clearContents();
  sheet.getRange(1, 1, rows.length, headers.length).setValues(rows);
  sheet.setFrozenRows(1);
  sheet.getRange(1, 1, 1, headers.length).setFontWeight("bold");
  sheet.autoResizeColumns(1, headers.length);
}

function connectTikTokAccount() {
  const properties = PropertiesService.getScriptProperties();
  const apiUrl = properties.getProperty("PABRIK_API_URL");
  const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
  if (!apiUrl || !apiUrl.toLowerCase().startsWith("https://") || !webhookSecret) {
    SpreadsheetApp.getUi().alert("Konfigurasi PABRIK_API_URL dan PABRIK_WEBHOOK_SECRET belum lengkap.");
    return;
  }
  const connectUrl = apiUrl.replace(
    /\/webhooks\/ideas\/?$/i,
    "/webhooks/distribution/tiktok/connect"
  );
  const response = UrlFetchApp.fetch(connectUrl, {
    method: "post",
    headers: {"X-Webhook-Secret": webhookSecret},
    muteHttpExceptions: true
  });
  if (response.getResponseCode() !== 200) {
    SpreadsheetApp.getUi().alert("Tidak dapat memulai koneksi TikTok (HTTP " + response.getResponseCode() + ").");
    return;
  }
  const authorizationUrl = JSON.parse(response.getContentText()).authorization_url;
  const safeUrl = String(authorizationUrl || "").replace(/&/g, "&amp;").replace(/\"/g, "&quot;");
  if (!safeUrl.startsWith("https://www.tiktok.com/")) {
    SpreadsheetApp.getUi().alert("Backend mengembalikan URL otorisasi yang tidak valid.");
    return;
  }
  const html = HtmlService.createHtmlOutput(
    '<p>Buka TikTok untuk menghubungkan akun:</p><p><a target="_blank" rel="noopener" href="' +
    safeUrl + '">Hubungkan TikTok</a></p>'
  ).setWidth(380).setHeight(130);
  SpreadsheetApp.getUi().showModalDialog(html, "Hubungkan TikTok");
}

function handleReadyIdeaEdit(event) {
  if (!event || !event.range) return;

  const editedRange = event.range;
  if (editedRange.getNumRows() !== 1 || editedRange.getNumColumns() !== 1) return;

  const sheet = editedRange.getSheet();
  if (sheet.getName() === "Script Review") {
    handleScriptReviewEdit(event);
    return;
  }
  if (sheet.getName() === "Video Review") {
    handleVideoReviewEdit(event);
    return;
  }
  if (sheet.getName() === "TikTok Publish") {
    handleTikTokPublishEdit(event);
    return;
  }
  if (sheet.getName() === "Learning Recommendations") {
    handleLearningRecommendationEdit_(event);
    return;
  }
  const row = editedRange.getRow();
  if (row < 2) return;

  const lastColumn = sheet.getLastColumn();
  const headers = sheet.getRange(1, 1, 1, lastColumn).getDisplayValues()[0];
  const columns = headerColumns_(headers);
  if (!columns.Status || editedRange.getColumn() !== columns.Status) return;
  const requestedStatus = String(sheet.getRange(row, columns.Status).getDisplayValue()).trim();
  if (["READY", "READY_FOR_INTELLIGENCE", "READY_FOR_PRODUCTION"].indexOf(requestedStatus) === -1) return;

  const lock = LockService.getDocumentLock();
  if (!lock.tryLock(5000)) return;

  try {
    if (String(sheet.getRange(row, columns.Status).getDisplayValue()).trim() !== requestedStatus) return;
    const properties = PropertiesService.getScriptProperties();
    const apiUrl = properties.getProperty("PABRIK_API_URL");
    const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
    if (!apiUrl || !apiUrl.toLowerCase().startsWith("https://") || !webhookSecret) {
      writeRowResult_(sheet, row, columns, "ERROR", "", "Webhook configuration is missing.");
      return;
    }

    if (requestedStatus === "READY_FOR_INTELLIGENCE") {
      const contentId = columns["Content ID"]
        ? String(sheet.getRange(row, columns["Content ID"]).getDisplayValue()).trim()
        : "";
      if (!contentId) {
        writeRowResult_(sheet, row, columns, "NEEDS_REVISION", "", "A validated Content ID is required to start Phase 2.");
        return;
      }
      const startUrl = apiUrl.replace(
        /\/webhooks\/ideas\/?$/i,
        "/webhooks/contents/" + encodeURIComponent(contentId) + "/start-intelligence"
      );
      const startResponse = UrlFetchApp.fetch(startUrl, {
        method: "post",
        headers: {"X-Webhook-Secret": webhookSecret},
        muteHttpExceptions: true
      });
      if (startResponse.getResponseCode() !== 200) {
        writeRowResult_(sheet, row, columns, "ERROR", contentId, "Phase 2 could not be queued (HTTP " + startResponse.getResponseCode() + ").");
        return;
      }
      const startResult = JSON.parse(startResponse.getContentText());
      writeRowResult_(sheet, row, columns, startResult.status, contentId, "Content Intelligence queued for processing.");
      return;
    }

    if (requestedStatus === "READY_FOR_PRODUCTION") {
      const contentId = columns["Content ID"]
        ? String(sheet.getRange(row, columns["Content ID"]).getDisplayValue()).trim()
        : "";
      if (!contentId) {
        writeRowResult_(sheet, row, columns, "NEEDS_REVISION", "", "An approved Content ID is required to start video production.");
        return;
      }
      const startUrl = apiUrl.replace(
        /\/webhooks\/ideas\/?$/i,
        "/webhooks/contents/" + encodeURIComponent(contentId) + "/start-production"
      );
      const startResponse = UrlFetchApp.fetch(startUrl, {
        method: "post",
        headers: {"X-Webhook-Secret": webhookSecret},
        muteHttpExceptions: true
      });
      const responseCode = startResponse.getResponseCode();
      if (responseCode !== 200 && responseCode !== 202) {
        writeRowResult_(sheet, row, columns, "ERROR", contentId, "Video production could not be queued (HTTP " + responseCode + ").");
        return;
      }
      const startResult = JSON.parse(startResponse.getContentText());
      writeRowResult_(sheet, row, columns, startResult.status, contentId, "Video production queued for processing.");
      return;
    }

    const values = sheet.getRange(row, 1, 1, lastColumn).getValues()[0];
    const payload = {
      spreadsheet_id: event.source.getId(),
      sheet_id: sheet.getSheetId(),
      row_id: row,
      idea_id: cellValue_(values, columns["Idea ID"]),
      idea: cellValue_(values, columns["Content Idea"]),
      category: cellValue_(values, columns.Category),
      target_audience: cellValue_(values, columns["Target Audience"]),
      domain_knowledge: cellValue_(values, columns["Domain Knowledge"])
    };

    if (!payload.idea || !payload.category || !payload.target_audience) {
      writeRowResult_(sheet, row, columns, "NEEDS_REVISION", "", "Complete the required idea fields.");
      return;
    }

    sheet.getRange(row, columns.Status).setValue("SUBMITTING");
    const response = UrlFetchApp.fetch(apiUrl, {
      method: "post",
      contentType: "application/json",
      headers: {"X-Webhook-Secret": webhookSecret},
      payload: JSON.stringify(payload),
      muteHttpExceptions: true
    });
    const responseCode = response.getResponseCode();
    const responseText = response.getContentText();

    if (responseCode !== 200 && responseCode !== 202) {
      const note = responseCode === 409
        ? "Source row changed after acceptance; create a new row or resolve the existing intake."
        : "Backend rejected the request (HTTP " + responseCode + ").";
      writeRowResult_(sheet, row, columns, responseCode === 422 ? "NEEDS_REVISION" : "ERROR", "", note);
      return;
    }

    const result = JSON.parse(responseText);
    writeRowResult_(
      sheet,
      row,
      columns,
      result.status || "IDEA_RECEIVED",
      result.content_id || "",
      "Workflow " + (result.workflow_id || "accepted") + (result.idempotent ? " (duplicate delivery)." : ".")
    );
  } catch (error) {
    writeRowResult_(sheet, row, columns, "ERROR", "", "Intake could not be completed; set Status to READY to retry.");
  } finally {
    lock.releaseLock();
  }
}

function syncPendingIdeaStatuses() {
  const lock = LockService.getDocumentLock();
  if (!lock.tryLock(5000)) return;

  try {
    const properties = PropertiesService.getScriptProperties();
    const spreadsheetId = properties.getProperty("PABRIK_SPREADSHEET_ID");
    const apiUrl = properties.getProperty("PABRIK_API_URL");
    const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
    if (!spreadsheetId || !apiUrl || !webhookSecret) return;

    const spreadsheet = SpreadsheetApp.openById(spreadsheetId);
    const webhookPattern = /\/webhooks\/ideas\/?$/i;
    if (!apiUrl.toLowerCase().startsWith("https://") || !webhookPattern.test(apiUrl)) return;

    spreadsheet.getSheets().forEach(function (sheet) {
      const lastRow = sheet.getLastRow();
      const lastColumn = sheet.getLastColumn();
      if (lastRow < 2 || lastColumn < 1) return;

      const headers = sheet.getRange(1, 1, 1, lastColumn).getDisplayValues()[0];
      const columns = headerColumns_(headers);
      if (!columns.Status || !columns["Content ID"]) return;

      const rows = sheet.getRange(2, 1, lastRow - 1, lastColumn).getDisplayValues();
      rows.forEach(function (values, index) {
        const row = index + 2;
        const currentStatus = cellValue_(values, columns.Status);
        const contentId = cellValue_(values, columns["Content ID"]);
        const pendingStatuses = [
          "IDEA_RECEIVED", "QUEUED_FOR_PHASE2", "RESEARCHING", "FACT_CHECKING",
          "STRATEGIZING", "SCRIPT_GENERATING", "SCRIPT_QC",
          "SCRIPT_REVISION_REQUESTED", "WAITING_SCRIPT_APPROVAL", "SCRIPT_APPROVED",
          "PRODUCTION_QUEUED", "PRODUCTION_PLANNING",
          "VOICE_GENERATING", "RENDERING", "VIDEO_QC", "WAITING_VIDEO_APPROVAL",
          "VIDEO_REVISION_REQUESTED"
        ];
        if (pendingStatuses.indexOf(currentStatus) === -1 || !contentId) return;

        const statusUrl = apiUrl.replace(
          webhookPattern,
          "/webhooks/contents/" + encodeURIComponent(contentId) + "/status"
        );
        const response = UrlFetchApp.fetch(statusUrl, {
          method: "get",
          headers: {"X-Webhook-Secret": webhookSecret},
          muteHttpExceptions: true
        });
        if (response.getResponseCode() !== 200) return;

        const result = JSON.parse(response.getContentText());
        if (!result.status || result.status === currentStatus) return;

        // Recheck after the network call so an edit made during polling is preserved.
        if (
          String(sheet.getRange(row, columns.Status).getDisplayValue()).trim() !== currentStatus ||
          String(sheet.getRange(row, columns["Content ID"]).getDisplayValue()).trim() !== contentId
        ) return;

        const note = result.error_code
          ? "Workflow needs attention (" + result.error_code + ")."
          : "Workflow " + (result.workflow_status || "updated").toLowerCase() + ".";
        writeRowResult_(sheet, row, columns, result.status, contentId, note);
      });
    });
    syncPendingScriptReviews_(spreadsheet, apiUrl, webhookSecret);
    syncPendingVideoReviews_(spreadsheet, apiUrl, webhookSecret);
    syncPendingTikTokPublications_(spreadsheet, apiUrl, webhookSecret);
    syncAnalyticsDashboard_(spreadsheet, apiUrl, webhookSecret);
  } finally {
    lock.releaseLock();
  }
}

function syncPendingScriptReviews_(spreadsheet, apiUrl, webhookSecret) {
  const scriptReviewHeaders = [
    "Content ID", "Script ID", "Script Version", "Title", "Hook", "Script Draft",
    "Caption", "Hashtags", "Estimated Duration (sec)", "QC Status", "Provider Mode",
    "Review Decision", "Reviewer Feedback", "Review Status", "Sources"
  ];
  let sheet = spreadsheet.getSheetByName("Script Review");
  if (!sheet) sheet = spreadsheet.insertSheet("Script Review");
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, scriptReviewHeaders.length).setValues([scriptReviewHeaders]);
    sheet.setFrozenRows(1);
    sheet.getRange(1, 1, 1, scriptReviewHeaders.length).setFontWeight("bold");
    sheet.getRange(2, 12, 1000, 1).setDataValidation(
      SpreadsheetApp.newDataValidation()
        .requireValueInList(["APPROVED", "REVISION_REQUESTED", "REJECTED"], true)
        .setAllowInvalid(false)
        .build()
    );
  }

  const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0];
  const columns = headerColumns_(headers);
  if (!columns["Script ID"] || !columns["Review Decision"] || !columns["Script Version"]) return;

  const pendingUrl = apiUrl.replace(
    /\/webhooks\/ideas\/?$/i,
    "/webhooks/scripts/reviews/pending"
  );
  const response = UrlFetchApp.fetch(pendingUrl, {
    method: "get",
    headers: {"X-Webhook-Secret": webhookSecret},
    muteHttpExceptions: true
  });
  if (response.getResponseCode() !== 200) return;

  const payload = JSON.parse(response.getContentText());
  const existingRows = {};
  if (sheet.getLastRow() > 1) {
    sheet.getRange(2, columns["Script ID"], sheet.getLastRow() - 1, 1)
      .getDisplayValues()
      .forEach(function (value, index) {
        if (value[0]) existingRows[value[0]] = index + 2;
      });
  }

  (payload.reviews || []).forEach(function (review) {
    const row = existingRows[review.script_id] || sheet.getLastRow() + 1;
    const content = review.structured_content || {};
    const qc = review.qc_report || {};
    const sourceUrls = (content.reference_urls || []).slice();
    (content.beats || []).forEach(function (beat) {
      (beat.source_urls || []).forEach(function (url) {
        sourceUrls.push(url);
      });
    });
    const values = {
      "Content ID": review.content_id,
      "Script ID": review.script_id,
      "Script Version": review.version,
      "Title": content.title || "",
      "Hook": content.hook || "",
      "Script Draft": review.body || "",
      "Caption": content.caption || "",
      "Hashtags": (content.hashtags || []).join(" "),
      "Estimated Duration (sec)": content.estimated_duration_seconds || "",
      "QC Status": qc.passed ? "PASSED" : "FAILED",
      "Provider Mode": review.mock ? "MOCK — TEST ONLY" : "LIVE",
      "Sources": Array.from(new Set(sourceUrls)).join("\n")
    };
    Object.keys(values).forEach(function (name) {
      if (columns[name]) sheet.getRange(row, columns[name]).setValue(values[name]);
    });
    if (!existingRows[review.script_id] && columns["Review Decision"]) {
      sheet.getRange(row, columns["Review Decision"]).clearContent();
      if (columns["Reviewer Feedback"]) sheet.getRange(row, columns["Reviewer Feedback"]).clearContent();
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("WAITING_FOR_REVIEW");
    }
  });
}

function syncPendingVideoReviews_(spreadsheet, apiUrl, webhookSecret) {
  const headers = [
    "Content ID", "Script ID", "Script Version", "Render ID", "Render Version",
    "Preview URL", "Duration (sec)", "Resolution", "QC Status", "QC Report",
    "Review Decision", "Reviewer Feedback", "Review Status"
  ];
  let sheet = spreadsheet.getSheetByName("Video Review");
  if (!sheet) sheet = spreadsheet.insertSheet("Video Review");
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
    sheet.setFrozenRows(1);
    sheet.getRange(1, 1, 1, headers.length).setFontWeight("bold");
    sheet.getRange(2, 11, 1000, 1).setDataValidation(
      SpreadsheetApp.newDataValidation()
        .requireValueInList(["APPROVED", "REVISION_REQUESTED", "REJECTED"], true)
        .setAllowInvalid(false)
        .build()
    );
  }
  const columns = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
  if (!columns["Render ID"] || !columns["Review Decision"] || !columns["Render Version"]) return;
  const pendingUrl = apiUrl.replace(/\/webhooks\/ideas\/?$/i, "/webhooks/videos/reviews/pending");
  const response = UrlFetchApp.fetch(pendingUrl, {
    method: "get",
    headers: {"X-Webhook-Secret": webhookSecret},
    muteHttpExceptions: true
  });
  if (response.getResponseCode() !== 200) return;
  const payload = JSON.parse(response.getContentText());
  const existingRows = {};
  if (sheet.getLastRow() > 1) {
    sheet.getRange(2, columns["Render ID"], sheet.getLastRow() - 1, 1)
      .getDisplayValues().forEach(function (value, index) {
        if (value[0]) existingRows[value[0]] = index + 2;
      });
  }
  (payload.reviews || []).forEach(function (review) {
    const row = existingRows[review.render_id] || sheet.getLastRow() + 1;
    const values = {
      "Content ID": review.content_id,
      "Script ID": review.script_id,
      "Script Version": review.script_version,
      "Render ID": review.render_id,
      "Render Version": review.render_version,
      "Preview URL": review.preview_url,
      "Duration (sec)": review.duration_seconds || "",
      "Resolution": review.resolution || "",
      "QC Status": review.qc_report && review.qc_report.passed ? "PASSED" : "FAILED",
      "QC Report": JSON.stringify(review.qc_report || {})
    };
    Object.keys(values).forEach(function (name) {
      if (columns[name]) sheet.getRange(row, columns[name]).setValue(values[name]);
    });
    if (!existingRows[review.render_id]) {
      if (columns["Review Decision"]) sheet.getRange(row, columns["Review Decision"]).clearContent();
      if (columns["Reviewer Feedback"]) sheet.getRange(row, columns["Reviewer Feedback"]).clearContent();
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("WAITING_FOR_REVIEW");
    }
  });
}

function handleVideoReviewEdit(event) {
  const sheet = event.range.getSheet();
  const row = event.range.getRow();
  if (row < 2) return;
  const columns = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
  if (!columns["Review Decision"] || !columns["Render ID"] || !columns["Render Version"] ||
      (event.range.getColumn() !== columns["Review Decision"] &&
       event.range.getColumn() !== columns["Reviewer Feedback"])) return;
  const lock = LockService.getDocumentLock();
  if (!lock.tryLock(5000)) return;
  try {
    const decision = String(sheet.getRange(row, columns["Review Decision"]).getDisplayValue()).trim();
    if (["APPROVED", "REVISION_REQUESTED", "REJECTED"].indexOf(decision) === -1) return;
    const reviewStatus = columns["Review Status"]
      ? String(sheet.getRange(row, columns["Review Status"]).getDisplayValue()).trim() : "";
    if (["RECORDED", "ALREADY_RECORDED"].indexOf(reviewStatus) !== -1) return;
    const feedback = columns["Reviewer Feedback"]
      ? String(sheet.getRange(row, columns["Reviewer Feedback"]).getDisplayValue()).trim() : "";
    if (decision === "REVISION_REQUESTED" && !feedback) {
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("FEEDBACK_REQUIRED");
      return;
    }
    const renderId = String(sheet.getRange(row, columns["Render ID"]).getDisplayValue()).trim();
    const version = Number(sheet.getRange(row, columns["Render Version"]).getDisplayValue());
    const contentId = String(sheet.getRange(row, columns["Content ID"]).getDisplayValue()).trim();
    if (!renderId || !version) return;
    const properties = PropertiesService.getScriptProperties();
    const apiUrl = properties.getProperty("PABRIK_API_URL");
    const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
    if (!apiUrl || !apiUrl.toLowerCase().startsWith("https://") || !webhookSecret) {
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("CONFIGURATION_ERROR");
      return;
    }
    const reviewUrl = apiUrl.replace(
      /\/webhooks\/ideas\/?$/i,
      "/webhooks/renders/" + encodeURIComponent(renderId) + "/review"
    );
    const reviewer = properties.getProperty("PABRIK_REVIEWER") || "sheet_reviewer";
    const feedbackHash = Utilities.base64EncodeWebSafe(Utilities.computeDigest(
      Utilities.DigestAlgorithm.SHA_256, reviewer + "\n" + feedback
    ));
    const response = UrlFetchApp.fetch(reviewUrl, {
      method: "post",
      contentType: "application/json",
      headers: {"X-Webhook-Secret": webhookSecret},
      payload: JSON.stringify({
        render_version: version,
        decision: decision,
        reviewer: reviewer,
        feedback: feedback,
        submission_key: renderId + ":" + version + ":" + decision + ":" + feedbackHash
      }),
      muteHttpExceptions: true
    });
    const responseCode = response.getResponseCode();
    let result = null;
    if (responseCode === 200) {
      result = JSON.parse(response.getContentText());
      syncIdeaStatusFromReview_(event.source, contentId, result.status);
    }
    if (columns["Review Status"]) {
      sheet.getRange(row, columns["Review Status"]).setValue(
        responseCode === 200 ? (result && result.idempotent ? "ALREADY_RECORDED" : "RECORDED") : "ERROR_HTTP_" + responseCode
      );
    }
  } catch (error) {
    if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("ERROR");
  } finally {
    lock.releaseLock();
  }
}

function syncPendingTikTokPublications_(spreadsheet, apiUrl, webhookSecret) {
  const headers = [
    "Content ID", "Render ID", "Render Version", "Preview URL", "TikTok Account",
    "TikTok Max Duration (seconds)", "Status",
    "Publish Action", "Caption", "Scheduled At", "Privacy Level", "Allow Comments",
    "Allow Duet", "Allow Stitch", "Commercial Content Disclosure", "Own Brand Promotion", "Branded Content",
    "Account Private Confirmed", "TikTok Policy Reviewed", "TikTok Consent", "Consent Text",
    "Reviewer", "Publication ID", "TikTok Post ID", "Publication URL", "Processing Note", "Review Status"
  ];
  let sheet = spreadsheet.getSheetByName("TikTok Publish");
  if (!sheet) sheet = spreadsheet.insertSheet("TikTok Publish");
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
    sheet.setFrozenRows(1);
    sheet.getRange(1, 1, 1, headers.length).setFontWeight("bold");
  }
  let columns = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
  headers.forEach(function (name) {
    if (!columns[name]) {
      const nextColumn = sheet.getLastColumn() + 1;
      sheet.getRange(1, nextColumn).setValue(name).setFontWeight("bold");
    }
  });
  columns = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
  if (!columns["Render ID"] || !columns["Publish Action"] || !columns["Status"]) return;
  sheet.getRange(1, columns["Status"]).setNote(
    "Setelah video dikirim, TikTok mungkin memerlukan beberapa menit untuk memproses dan menampilkannya."
  );
  const endpoint = apiUrl.replace(/\/webhooks\/ideas\/?$/i, "/webhooks/distribution/tiktok/pending");
  const response = UrlFetchApp.fetch(endpoint, {
    method: "get",
    headers: {"X-Webhook-Secret": webhookSecret},
    muteHttpExceptions: true
  });
  if (response.getResponseCode() !== 200) return;
  const payload = JSON.parse(response.getContentText());
  const existingRows = {};
  if (sheet.getLastRow() > 1) {
    sheet.getRange(2, columns["Render ID"], sheet.getLastRow() - 1, 1)
      .getDisplayValues().forEach(function (value, index) {
        if (value[0]) existingRows[value[0]] = index + 2;
      });
  }
  const systemValues = function (item, account, publication) {
    return {
      "Content ID": item.content_id,
      "Render ID": item.render_id,
      "Render Version": item.render_version,
      "Preview URL": item.preview_url || "",
      "TikTok Account": account,
      "TikTok Max Duration (seconds)": payload.max_video_post_duration_sec || "",
      "Status": item.status,
      "Publication ID": item.publication_id || "",
      "TikTok Post ID": item.platform_post_id || "",
      "Publication URL": item.publication_url || "",
      "Processing Note": item.last_error_code || ""
    };
  };
  const items = (payload.candidates || []).concat(payload.publications || []);
  items.forEach(function (item) {
    const row = existingRows[item.render_id] || sheet.getLastRow() + 1;
    const isNew = !existingRows[item.render_id];
    const values = systemValues(item, payload.account_display_name, item);
    Object.keys(values).forEach(function (name) {
      if (columns[name]) sheet.getRange(row, columns[name]).setValue(values[name]);
    });
    if (columns["Review Status"] && item.status === "NEEDS_PUBLISH_APPROVAL" &&
        String(sheet.getRange(row, columns["Review Status"]).getDisplayValue()) === "PREPARING_MEDIA") {
      sheet.getRange(row, columns["Review Status"]).clearContent();
    }
    if (columns["Caption"] && isNew) sheet.getRange(row, columns["Caption"]).setValue(item.caption || "");
    if (columns["Consent Text"] && isNew) {
      sheet.getRange(row, columns["Consent Text"]).setValue("By posting, you agree to TikTok's Music Usage Confirmation");
    }
    if (columns["Reviewer"] && isNew) {
      sheet.getRange(row, columns["Reviewer"]).setValue(PropertiesService.getScriptProperties().getProperty("PABRIK_REVIEWER") || "sheet_reviewer");
    }
    if (columns["Publish Action"]) {
      const actionValues = item.status === "AVAILABLE_TO_PREPARE" || item.can_prepare
        ? ["PREPARE_TIKTOK_VERSION"]
        : (item.status === "NEEDS_PUBLISH_APPROVAL"
          ? ["APPROVED", "CANCELLED"]
          : (item.can_cancel ? ["CANCELLED"] : []));
      if (actionValues.length) {
        sheet.getRange(row, columns["Publish Action"]).setDataValidation(
          SpreadsheetApp.newDataValidation().requireValueInList(actionValues, true).setAllowInvalid(false).build()
        );
      } else {
        sheet.getRange(row, columns["Publish Action"]).clearDataValidations();
      }
    }
    if (columns["Privacy Level"] && item.status === "NEEDS_PUBLISH_APPROVAL") {
      const privacyOptions = payload.privacy_level_options || [];
      const properties = PropertiesService.getScriptProperties();
      properties.setProperty("PABRIK_TIKTOK_PRIVACY_" + item.render_id, JSON.stringify(privacyOptions));
      const brandedContent = columns["Branded Content"] &&
        sheet.getRange(row, columns["Branded Content"]).getValue() === true;
      const availablePrivacy = brandedContent
        ? privacyOptions.filter(function (value) { return value !== "SELF_ONLY"; })
        : privacyOptions;
      if (availablePrivacy.length) {
        sheet.getRange(row, columns["Privacy Level"]).setDataValidation(
          SpreadsheetApp.newDataValidation()
            .requireValueInList(availablePrivacy, true)
            .setAllowInvalid(false).build()
        );
        if (brandedContent && sheet.getRange(row, columns["Privacy Level"]).getDisplayValue() === "SELF_ONLY") {
          sheet.getRange(row, columns["Privacy Level"]).clearContent();
        }
      } else {
        sheet.getRange(row, columns["Privacy Level"]).clearDataValidations();
        if (brandedContent) sheet.getRange(row, columns["Privacy Level"]).clearContent();
      }
    }
    ["Allow Comments", "Allow Duet", "Allow Stitch", "Commercial Content Disclosure", "Own Brand Promotion", "Branded Content",
      "Account Private Confirmed", "TikTok Policy Reviewed", "TikTok Consent"].forEach(function (name) {
      if (!columns[name]) return;
      const cell = sheet.getRange(row, columns[name]);
      cell.setDataValidation(SpreadsheetApp.newDataValidation().requireCheckbox().build());
      if (isNew) cell.setValue(false);
    });
    const disabled = {
      "Allow Comments": payload.comment_disabled,
      "Allow Duet": payload.duet_disabled,
      "Allow Stitch": payload.stitch_disabled
    };
    Object.keys(disabled).forEach(function (name) {
      if (!columns[name]) return;
      const cell = sheet.getRange(row, columns[name]);
      cell.setBackground(disabled[name] ? "#e0e0e0" : "#ffffff");
      cell.setNote(disabled[name] ? "Tidak tersedia menurut pengaturan akun TikTok saat ini." : "");
    });
    if (columns["Branded Content"]) {
      const canUseBrandedContent = (payload.privacy_level_options || []).some(function (value) {
        return value !== "SELF_ONLY";
      });
      sheet.getRange(row, columns["Branded Content"]).setNote(
        canUseBrandedContent ? "" : "Branded Content membutuhkan visibilitas selain SELF_ONLY."
      );
    }
    if (columns["Account Private Confirmed"]) {
      sheet.getRange(row, columns["Account Private Confirmed"]).setNote(
        payload.audited_client
          ? "Konfirmasi ini tidak diperlukan karena klien TikTok telah diaudit."
          : "Wajib dikonfirmasi untuk uji publikasi SELF_ONLY dengan klien yang belum diaudit."
      );
    }
    if (item.approval_recorded) {
      const approvedValues = {
        "Caption": item.caption || "",
        "Scheduled At": item.scheduled_at ? new Date(item.scheduled_at) : "",
        "Privacy Level": item.privacy_level || "",
        "Allow Comments": item.allow_comments,
        "Allow Duet": item.allow_duet,
        "Allow Stitch": item.allow_stitch,
        "Commercial Content Disclosure": item.commercial_content_disclosure,
        "Own Brand Promotion": item.brand_organic_toggle,
        "Branded Content": item.brand_content_toggle,
        "Account Private Confirmed": item.account_private_confirmed,
        "TikTok Policy Reviewed": item.content_policy_reviewed,
        "TikTok Consent": item.consent,
        "Consent Text": item.consent_text || "",
        "Reviewer": item.approved_by || "",
        "Review Status": "RECORDED"
      };
      Object.keys(approvedValues).forEach(function (name) {
        if (columns[name]) sheet.getRange(row, columns[name]).setValue(approvedValues[name]);
      });
    }
  });
}

function handleTikTokPublishEdit(event) {
  const sheet = event.range.getSheet();
  const row = event.range.getRow();
  if (row < 2) return;
  const columns = headerColumns_(sheet.getRange(1, 1, 1, sheet.getLastColumn()).getDisplayValues()[0]);
  if (!columns["Publish Action"]) return;
  const editedColumn = event.range.getColumn();
  const disclosureFields = ["Commercial Content Disclosure", "Own Brand Promotion", "Branded Content"];
  if (disclosureFields.some(function (name) { return columns[name] === editedColumn; })) {
    let disclosure = columns["Commercial Content Disclosure"] &&
      sheet.getRange(row, columns["Commercial Content Disclosure"]).getValue() === true;
    let ownBrand = columns["Own Brand Promotion"] &&
      sheet.getRange(row, columns["Own Brand Promotion"]).getValue() === true;
    let brandedContent = columns["Branded Content"] &&
      sheet.getRange(row, columns["Branded Content"]).getValue() === true;
    if (!disclosure) {
      if (editedColumn === columns["Commercial Content Disclosure"]) {
        if (columns["Own Brand Promotion"]) sheet.getRange(row, columns["Own Brand Promotion"]).setValue(false);
        if (columns["Branded Content"]) sheet.getRange(row, columns["Branded Content"]).setValue(false);
        ownBrand = false;
        brandedContent = false;
      }
    }
    const consentText = brandedContent
      ? "By posting, you agree to TikTok's Branded Content Policy and Music Usage Confirmation."
      : "By posting, you agree to TikTok's Music Usage Confirmation";
    if (columns["Consent Text"]) sheet.getRange(row, columns["Consent Text"]).setValue(consentText);
    if (columns["TikTok Consent"]) sheet.getRange(row, columns["TikTok Consent"]).setValue(false);
    if (columns["Privacy Level"]) {
      const renderId = String(sheet.getRange(row, columns["Render ID"]).getDisplayValue()).trim();
      const optionsRaw = PropertiesService.getScriptProperties().getProperty(
        "PABRIK_TIKTOK_PRIVACY_" + renderId
      );
      let options = [];
      try { options = JSON.parse(optionsRaw || "[]"); } catch (ignored) {}
      const available = brandedContent
        ? options.filter(function (value) { return value !== "SELF_ONLY"; })
        : options;
      const privacyCell = sheet.getRange(row, columns["Privacy Level"]);
      if (available.length) {
        privacyCell.setDataValidation(
          SpreadsheetApp.newDataValidation().requireValueInList(available, true).setAllowInvalid(false).build()
        );
      } else {
        privacyCell.clearDataValidations();
      }
      if (brandedContent && privacyCell.getDisplayValue() === "SELF_ONLY") privacyCell.clearContent();
      privacyCell.setNote(brandedContent ? "Branded Content membutuhkan visibilitas selain SELF_ONLY." : "");
    }
    if (disclosure !== (ownBrand || brandedContent) && columns["Commercial Content Disclosure"]) {
      sheet.getRange(row, columns["Commercial Content Disclosure"]).setNote(
        "Enable this disclosure when selecting Your Brand or Branded Content, and select at least one type."
      );
    } else if (columns["Commercial Content Disclosure"]) {
      sheet.getRange(row, columns["Commercial Content Disclosure"]).setNote("");
    }
    return;
  }
  if (editedColumn !== columns["Publish Action"]) return;
  const lock = LockService.getDocumentLock();
  if (!lock.tryLock(5000)) return;
  try {
    const action = String(sheet.getRange(row, columns["Publish Action"]).getDisplayValue()).trim();
    if (!["PREPARE_TIKTOK_VERSION", "APPROVED", "CANCELLED"].includes(action)) return;
    const reviewStatus = columns["Review Status"]
      ? String(sheet.getRange(row, columns["Review Status"]).getDisplayValue()).trim() : "";
    if (action !== "PREPARE_TIKTOK_VERSION" && action !== "CANCELLED" &&
        ["RECORDED", "ALREADY_RECORDED", "PREPARING_MEDIA", "SCHEDULED", "PUBLISH_QUEUED"].includes(reviewStatus)) return;
    const properties = PropertiesService.getScriptProperties();
    const apiUrl = properties.getProperty("PABRIK_API_URL");
    const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
    if (!apiUrl || !apiUrl.toLowerCase().startsWith("https://") || !webhookSecret) {
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("CONFIGURATION_ERROR");
      return;
    }
    const renderId = String(sheet.getRange(row, columns["Render ID"]).getDisplayValue()).trim();
    const renderVersion = Number(sheet.getRange(row, columns["Render Version"]).getDisplayValue());
    if (!renderId || !renderVersion) return;
    let endpoint;
    let body;
    if (action === "PREPARE_TIKTOK_VERSION") {
      endpoint = apiUrl.replace(/\/webhooks\/ideas\/?$/i,
        "/webhooks/distribution/tiktok/renders/" + encodeURIComponent(renderId) + "/prepare");
      body = {render_version: renderVersion};
    } else {
      const publicationId = String(sheet.getRange(row, columns["Publication ID"]).getDisplayValue()).trim();
      if (!publicationId) return;
      endpoint = apiUrl.replace(/\/webhooks\/ideas\/?$/i,
        "/webhooks/distribution/tiktok/publications/" + encodeURIComponent(publicationId) + "/approval");
      const scheduled = columns["Scheduled At"] ? sheet.getRange(row, columns["Scheduled At"]).getValue() : "";
      const scheduleIso = scheduled instanceof Date && !isNaN(scheduled.getTime()) ? scheduled.toISOString() : null;
      body = {
        render_version: renderVersion,
        decision: action,
        caption: String(sheet.getRange(row, columns["Caption"]).getDisplayValue()).trim(),
        privacy_level: String(sheet.getRange(row, columns["Privacy Level"]).getDisplayValue()).trim(),
        allow_comments: columns["Allow Comments"] && sheet.getRange(row, columns["Allow Comments"]).getValue() === true,
        allow_duet: columns["Allow Duet"] && sheet.getRange(row, columns["Allow Duet"]).getValue() === true,
        allow_stitch: columns["Allow Stitch"] && sheet.getRange(row, columns["Allow Stitch"]).getValue() === true,
        commercial_content_disclosure: columns["Commercial Content Disclosure"] && sheet.getRange(row, columns["Commercial Content Disclosure"]).getValue() === true,
        brand_organic_toggle: columns["Own Brand Promotion"] && sheet.getRange(row, columns["Own Brand Promotion"]).getValue() === true,
        brand_content_toggle: columns["Branded Content"] && sheet.getRange(row, columns["Branded Content"]).getValue() === true,
        account_private_confirmed: columns["Account Private Confirmed"] && sheet.getRange(row, columns["Account Private Confirmed"]).getValue() === true,
        content_policy_reviewed: columns["TikTok Policy Reviewed"] && sheet.getRange(row, columns["TikTok Policy Reviewed"]).getValue() === true,
        consent: columns["TikTok Consent"] && sheet.getRange(row, columns["TikTok Consent"]).getValue() === true,
        consent_text: String(sheet.getRange(row, columns["Consent Text"]).getDisplayValue()).trim(),
        scheduled_at: scheduleIso,
        reviewer: columns["Reviewer"] ? String(sheet.getRange(row, columns["Reviewer"]).getDisplayValue()).trim() : "sheet_reviewer",
        submission_key: "tiktok:" + publicationId + ":" + Utilities.base64EncodeWebSafe(
          Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, JSON.stringify(body || {}))
        )
      };
    }
    const response = UrlFetchApp.fetch(endpoint, {
      method: "post",
      contentType: "application/json",
      headers: {"X-Webhook-Secret": webhookSecret},
      payload: JSON.stringify(body),
      muteHttpExceptions: true
    });
    const code = response.getResponseCode();
    let result = {};
    try { result = JSON.parse(response.getContentText()); } catch (ignored) {}
    if (code >= 200 && code < 300) {
      if (columns["Publication ID"] && result.publication_id) {
        sheet.getRange(row, columns["Publication ID"]).setValue(result.publication_id);
      }
      if (columns["Status"] && result.status) sheet.getRange(row, columns["Status"]).setValue(result.status);
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue(
        action === "PREPARE_TIKTOK_VERSION" ? "PREPARING_MEDIA" : "RECORDED"
      );
      if (action === "APPROVED" && columns["Status"]) {
        sheet.getRange(row, columns["Status"]).setNote(
          "Setelah video dikirim, TikTok mungkin memerlukan beberapa menit untuk memproses dan menampilkannya."
        );
      }
    } else {
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("ERROR_HTTP_" + code);
      if (columns["Processing Note"]) sheet.getRange(row, columns["Processing Note"]).setValue(result.detail || "Request ditolak; periksa metadata dan status akun.");
    }
    if (columns["Publish Action"]) sheet.getRange(row, columns["Publish Action"]).clearContent();
  } catch (error) {
    if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("ERROR");
  } finally {
    lock.releaseLock();
  }
}

function handleScriptReviewEdit(event) {
  const editedRange = event.range;
  const sheet = editedRange.getSheet();
  const row = editedRange.getRow();
  if (row < 2) return;
  const lastColumn = sheet.getLastColumn();
  const columns = headerColumns_(sheet.getRange(1, 1, 1, lastColumn).getDisplayValues()[0]);
  if (
    !columns["Review Decision"] || !columns["Script ID"] ||
    !columns["Script Version"] || !columns["Content ID"] ||
    (
      editedRange.getColumn() !== columns["Review Decision"] &&
      editedRange.getColumn() !== columns["Reviewer Feedback"]
    )
  ) return;

  const lock = LockService.getDocumentLock();
  if (!lock.tryLock(5000)) return;
  try {
    const decision = String(sheet.getRange(row, columns["Review Decision"]).getDisplayValue()).trim();
    if (["APPROVED", "REVISION_REQUESTED", "REJECTED"].indexOf(decision) === -1) return;
    const reviewStatus = columns["Review Status"]
      ? String(sheet.getRange(row, columns["Review Status"]).getDisplayValue()).trim()
      : "";
    if (["RECORDED", "ALREADY_RECORDED"].indexOf(reviewStatus) !== -1) return;
    const feedback = columns["Reviewer Feedback"]
      ? String(sheet.getRange(row, columns["Reviewer Feedback"]).getDisplayValue()).trim()
      : "";
    if (decision === "REVISION_REQUESTED" && !feedback) {
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("FEEDBACK_REQUIRED");
      return;
    }
    const scriptId = String(sheet.getRange(row, columns["Script ID"]).getDisplayValue()).trim();
    const version = Number(sheet.getRange(row, columns["Script Version"]).getDisplayValue());
    if (!scriptId || !version) return;

    const properties = PropertiesService.getScriptProperties();
    const apiUrl = properties.getProperty("PABRIK_API_URL");
    const webhookSecret = properties.getProperty("PABRIK_WEBHOOK_SECRET");
    if (!apiUrl || !apiUrl.toLowerCase().startsWith("https://") || !webhookSecret) {
      if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("CONFIGURATION_ERROR");
      return;
    }

    const reviewUrl = apiUrl.replace(
      /\/webhooks\/ideas\/?$/i,
      "/webhooks/scripts/" + encodeURIComponent(scriptId) + "/review"
    );
    const reviewer = properties.getProperty("PABRIK_REVIEWER") || "sheet_reviewer";
    const feedbackHash = Utilities.base64EncodeWebSafe(
      Utilities.computeDigest(
        Utilities.DigestAlgorithm.SHA_256,
        reviewer + "\n" + feedback
      )
    );
    const payload = {
      script_version: version,
      decision: decision,
      reviewer: reviewer,
      feedback: feedback,
      submission_key: scriptId + ":" + version + ":" + decision + ":" + feedbackHash
    };
    const response = UrlFetchApp.fetch(reviewUrl, {
      method: "post",
      contentType: "application/json",
      headers: {"X-Webhook-Secret": webhookSecret},
      payload: JSON.stringify(payload),
      muteHttpExceptions: true
    });
    const responseCode = response.getResponseCode();
    let result = null;
    if (responseCode === 200) {
      result = JSON.parse(response.getContentText());
      const contentId = String(sheet.getRange(row, columns["Content ID"]).getDisplayValue()).trim();
      syncIdeaStatusFromReview_(event.source, contentId, result.status);
    }
    if (columns["Review Status"]) {
      sheet.getRange(row, columns["Review Status"]).setValue(
        responseCode === 200
          ? (result && result.idempotent ? "ALREADY_RECORDED" : "RECORDED")
          : "ERROR_HTTP_" + responseCode
      );
    }
  } catch (error) {
    if (columns["Review Status"]) sheet.getRange(row, columns["Review Status"]).setValue("ERROR");
  } finally {
    lock.releaseLock();
  }
}

function syncIdeaStatusFromReview_(spreadsheet, contentId, status) {
  if (!contentId || !status) return;
  spreadsheet.getSheets().forEach(function (sheet) {
    if (sheet.getName() === "Script Review" || sheet.getName() === "Video Review") return;
    const lastRow = sheet.getLastRow();
    const lastColumn = sheet.getLastColumn();
    if (lastRow < 2 || lastColumn < 1) return;
    const columns = headerColumns_(sheet.getRange(1, 1, 1, lastColumn).getDisplayValues()[0]);
    if (!columns.Status || !columns["Content ID"]) return;
    const rows = sheet.getRange(2, 1, lastRow - 1, lastColumn).getDisplayValues();
    rows.forEach(function (values, index) {
      if (cellValue_(values, columns["Content ID"]) !== contentId) return;
      writeRowResult_(sheet, index + 2, columns, status, contentId, "Script review decision recorded.");
    });
  });
}

function headerColumns_(headers) {
  const columns = {};
  headers.forEach(function (header, index) {
    const key = String(header || "").trim();
    if (key) columns[key] = index + 1;
  });
  return columns;
}

function safeSheetText_(value) {
  const text = String(value == null ? "" : value);
  return /^[=+\-@]/.test(text) ? "'" + text : text;
}

function cellValue_(values, column) {
  if (!column) return "";
  const value = values[column - 1];
  return value === null || value === undefined ? "" : String(value).trim();
}

function writeRowResult_(sheet, row, columns, status, contentId, note) {
  if (columns.Status) sheet.getRange(row, columns.Status).setValue(status);
  if (columns["Content ID"]) sheet.getRange(row, columns["Content ID"]).setValue(contentId);
  if (columns["Processing Note"]) sheet.getRange(row, columns["Processing Note"]).setValue(note);
}
