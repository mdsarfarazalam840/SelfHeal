/* SelfHeal dashboard runtime. No dependencies. */
(function () {
  "use strict";

  var config = window.SELFHEAL_CONFIG || {};
  var token = String(config.TINYBIRD_TOKEN || "");
  var host = String(config.TINYBIRD_HOST || "https://api.tinybird.co").replace(/\/$/, "");
  // The free plan allows 1,000 requests a day for the whole organization and each
  // cycle costs three. Idle is deliberately slow; the live window is opt-in and
  // bounded. See DESIGN.md "Refresh cadence".
  var REFRESH_MS = Number(config.REFRESH_MS || 120000);
  var LIVE_REFRESH_MS = Number(config.LIVE_REFRESH_MS || 5000);
  var LIVE_WINDOW_MS = Number(config.LIVE_WINDOW_MS || 120000);
  var repo = String(config.GITHUB_REPO || "");
  var ACTIONS_REFRESH_MS = Number(config.ACTIONS_REFRESH_MS || 90000);
  var ACTIONS_PAGE_SIZE = Number(config.ACTIONS_PAGE_SIZE || 10);

  var el = {
    mttr: document.getElementById("mttr-value"),
    mttrMeta: document.getElementById("mttr-meta"),
    remediations: document.getElementById("remediation-value"),
    denials: document.getElementById("denial-value"),
    denialMeta: document.getElementById("denial-meta"),
    automation: document.getElementById("automation-value"),
    throughputBody: document.getElementById("throughput-body"),
    throughputCount: document.getElementById("throughput-count"),
    auditList: document.getElementById("audit-list"),
    auditFoot: document.getElementById("audit-foot"),
    statusDot: document.getElementById("status-dot"),
    statusText: document.getElementById("status-text"),
    dataMode: document.getElementById("data-mode"),
    lastRefresh: document.getElementById("last-refresh"),
    liveToggle: document.getElementById("live-toggle"),
    density: document.getElementById("timeline-density"),
    pipelinesBody: document.getElementById("pipelines-body"),
    pipelinesCount: document.getElementById("pipelines-count"),
    pipelinesNote: document.getElementById("pipelines-note"),
    pipelinesPrev: document.getElementById("pipelines-prev"),
    pipelinesNext: document.getElementById("pipelines-next"),
    pipelinesPage: document.getElementById("pipelines-page")
  };

  var SVG_NS = "http://www.w3.org/2000/svg";

  function demoMttr() {
    var rows = [];
    var now = new Date();
    now.setMinutes(0, 0, 0);
    var pattern = [6, 4, 3, 5, 8, 11, 9, 7, 5, 4, 3, 2, 3, 4, 6, 9, 12, 10, 7, 5, 4, 3, 4, 6];
    for (var i = 0; i < 24; i += 1) {
      var hour = new Date(now.getTime() - (23 - i) * 3600000);
      var count = pattern[i];
      rows.push({
        hour: hour.toISOString(),
        remediations: count,
        mttr_minutes: 18 + (count % 5) * 2.5,
        p95_minutes: 34 + (count % 7) * 3
      });
    }
    return rows;
  }

  function demoAudit() {
    return [
      { environment: "production", target: "production", denials: 12, approvals: 31, total: 43, denial_rate: 27.91 },
      { environment: "staging", target: "staging", denials: 3, approvals: 44, total: 47, denial_rate: 6.38 },
      { environment: "development", target: "development", denials: 1, approvals: 19, total: 20, denial_rate: 5 }
    ];
  }

  function isPlaceholder(value) {
    return !value || value.indexOf("__") === 0;
  }

  function fetchPipe(path) {
    // The token travels as a query parameter, not an Authorization header: the
    // page is a static site on another origin, and a plain GET needs no CORS
    // preflight. The token is a read-only pipe token and is public by design.
    var url = host + path + "?token=" + encodeURIComponent(token);
    return fetch(url, { cache: "no-store" }).then(function (response) {
      if (!response.ok) {
        throw new Error("Tinybird " + response.status + " for " + path);
      }
      return response.json();
    }).then(function (body) {
      return Array.isArray(body.data) ? body.data : [];
    });
  }

  function formatNumber(value, digits) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) {
      return "--";
    }
    return Number(value).toFixed(digits === undefined ? 0 : digits);
  }

  function formatHour(value) {
    var text = String(value || "");
    var normalized = text.replace(" ", "T");
    // Tinybird returns a naive UTC DateTime ("2026-12-07 13:00:00"). Without an
    // explicit Z the browser parses it as local time and the hour shifts by the
    // viewer's offset.
    if (!/([Zz]|[+-]\d{2}:?\d{2})$/.test(normalized)) {
      normalized += "Z";
    }
    var date = new Date(normalized);
    if (Number.isNaN(date.getTime())) {
      return "--";
    }
    return date.toISOString().slice(5, 13).replace("T", " ") + "Z";
  }

  function clear(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function renderKpis(rows, auditRows) {
    var totalRemediations = 0;
    var weighted = 0;
    var hours = 0;
    rows.forEach(function (row) {
      var count = Number(row.remediations) || 0;
      totalRemediations += count;
      weighted += (Number(row.mttr_minutes) || 0) * count;
      hours += 1;
    });

    var mttr = totalRemediations > 0 ? weighted / totalRemediations : 0;
    var denials = 0;
    var approvals = 0;
    auditRows.forEach(function (row) {
      denials += Number(row.denials) || 0;
      approvals += Number(row.approvals) || 0;
    });

    el.mttr.textContent = totalRemediations > 0 ? formatNumber(mttr, 1) : "--";
    el.mttrMeta.textContent = hours > 0 ? hours + " hourly buckets" : "last 24 hours";
    el.remediations.textContent = formatNumber(totalRemediations);
    el.denials.textContent = formatNumber(denials);
    el.denialMeta.textContent = approvals + " approved decisions";

    var totalDecisions = denials + approvals;
    el.automation.textContent = totalDecisions > 0
      ? formatNumber((approvals / totalDecisions) * 100, 1) + "%"
      : "--";

    var denialRate = totalDecisions > 0 ? denials / totalDecisions : 0;
    el.statusDot.className = "status-dot " + (
      denialRate > 0.35 ? "status-dot--danger" :
      denialRate > 0.15 ? "status-dot--warning" :
      "status-dot--success"
    );
    el.statusText.textContent = denialRate > 0.35
      ? "Policy denials elevated"
      : denialRate > 0.15
        ? "Policy denials above baseline"
        : "All systems operational";
    el.statusDot.setAttribute("aria-hidden", "true");

    return { totalRemediations: totalRemediations, denials: denials, approvals: approvals };
  }

  function renderTable(rows) {
    clear(el.throughputBody);
    var recent = rows.slice(0, 12);

    if (recent.length === 0) {
      var emptyRow = document.createElement("tr");
      var emptyCell = document.createElement("td");
      emptyCell.colSpan = 4;
      emptyCell.className = "table-empty";
      emptyCell.textContent = "No data in range";
      emptyRow.appendChild(emptyCell);
      el.throughputBody.appendChild(emptyRow);
      el.throughputCount.textContent = "0 rows";
      return;
    }

    recent.forEach(function (row) {
      var tr = document.createElement("tr");
      [
        { value: formatHour(row.hour), numeric: false },
        { value: formatNumber(row.remediations), numeric: true },
        { value: formatNumber(row.mttr_minutes, 1), numeric: true },
        { value: formatNumber(row.p95_minutes, 1), numeric: true }
      ].forEach(function (cell) {
        var td = document.createElement("td");
        td.textContent = cell.value;
        if (cell.numeric) {
          td.className = "num";
        }
        tr.appendChild(td);
      });
      el.throughputBody.appendChild(tr);
    });

    el.throughputCount.textContent = recent.length + " rows";
  }

  function renderAudit(rows) {
    clear(el.auditList);
    if (rows.length === 0) {
      var empty = document.createElement("li");
      empty.className = "audit__empty";
      empty.textContent = "No policy decisions in range.";
      el.auditList.appendChild(empty);
      return;
    }

    var maxDenials = 1;
    rows.forEach(function (row) {
      maxDenials = Math.max(maxDenials, Number(row.denials) || 0);
    });

    rows.slice(0, 6).forEach(function (row) {
      var denials = Number(row.denials) || 0;
      var li = document.createElement("li");
      li.className = "audit__row";

      var target = document.createElement("span");
      target.className = "audit__target";
      target.textContent = String(row.target || "unknown");

      var count = document.createElement("span");
      count.className = "audit__count";
      count.textContent = formatNumber(denials);

      var env = document.createElement("span");
      env.className = "audit__env";
      env.textContent = String(row.environment || "unknown") + "  /  " +
        formatNumber(row.denial_rate, 1) + "% denied";

      var bar = document.createElement("span");
      bar.className = "audit__bar";
      var fill = document.createElement("span");
      fill.style.width = Math.max(4, (denials / maxDenials) * 100) + "%";
      bar.appendChild(fill);

      li.appendChild(target);
      li.appendChild(count);
      li.appendChild(env);
      li.appendChild(bar);
      el.auditList.appendChild(li);
    });
  }

  function renderDensity(rows) {
    if (!el.density) {
      return;
    }
    clear(el.density);
    if (rows.length === 0) {
      return;
    }

    var recent = rows.slice(0, 24).reverse();
    var max = 1;
    recent.forEach(function (row) {
      max = Math.max(max, Number(row.remediations) || 0);
    });

    var slot = 1152 / recent.length;
    recent.forEach(function (row, index) {
      var value = Number(row.remediations) || 0;
      var height = Math.max(2, Math.round((value / max) * 16));
      var rect = document.createElementNS(SVG_NS, "rect");
      rect.setAttribute("class", "timeline__bar");
      rect.setAttribute("x", String(24 + index * slot + slot * 0.2));
      rect.setAttribute("y", String(124 - height));
      rect.setAttribute("width", String(Math.max(4, slot * 0.6)));
      rect.setAttribute("height", String(height));
      el.density.appendChild(rect);
    });
  }

  function demoStageCounts() {
    var incidents = 0;
    demoMttr().forEach(function (row) {
      incidents += Number(row.remediations) || 0;
    });
    var approvals = 0;
    var denials = 0;
    demoAudit().forEach(function (row) {
      approvals += Number(row.approvals) || 0;
      denials += Number(row.denials) || 0;
    });
    return [
      { stage: "incident", events: incidents },
      { stage: "triage", events: incidents },
      { stage: "policy", events: approvals + denials },
      { stage: "remediation", events: incidents }
    ];
  }

  function renderCounts(stageRows) {
    var counts = {};
    (stageRows || []).forEach(function (row) {
      counts[String(row.stage)] = Number(row.events) || 0;
    });

    // Each stage is its own measurement from the stage_counts pipe. A stage with
    // no row is unknown rather than zero, so it keeps the placeholder.
    ["incident", "triage", "policy", "remediation"].forEach(function (stage) {
      var node = document.querySelector('[data-count="' + stage + '"]');
      if (node) {
        node.textContent = Object.prototype.hasOwnProperty.call(counts, stage)
          ? formatNumber(counts[stage])
          : "--";
      }
    });
  }

  function apply(rows, auditRows, stageRows, mode) {
    renderKpis(rows, auditRows);
    renderTable(rows);
    renderAudit(auditRows);
    renderDensity(rows);
    renderCounts(stageRows);

    el.auditFoot.textContent = auditRows.length === 0
      ? "Production requires explicit approval."
      : "Production requires explicit approval. " +
        auditRows.length + " environment and target pairs audited.";

    el.dataMode.textContent = mode === "live"
      ? "Live data from Tinybird."
      : "Sample data. Set TINYBIRD_TOKEN in frontend/config.js to show live data.";
    el.lastRefresh.textContent = "refreshed " + new Date().toISOString().slice(11, 19) + "Z";
  }

  var live = false;
  var liveUntil = 0;
  var timer = null;
  var inFlight = false;

  function nextInterval() {
    return live ? LIVE_REFRESH_MS : REFRESH_MS;
  }

  function schedule() {
    if (timer !== null) {
      window.clearTimeout(timer);
    }
    if (document.hidden) {
      timer = null;
      return;
    }
    timer = window.setTimeout(load, nextInterval());
  }

  function setLiveButton() {
    if (!el.liveToggle) {
      return;
    }
    el.liveToggle.setAttribute("aria-pressed", live ? "true" : "false");
    el.liveToggle.textContent = live ? "Live · 5s" : "Watch live";
  }

  function stopLive() {
    live = false;
    liveUntil = 0;
    setLiveButton();
    schedule();
  }

  function startLive() {
    live = true;
    liveUntil = Date.now() + LIVE_WINDOW_MS;
    setLiveButton();
    load();
  }

  function toggleLive() {
    if (live) {
      stopLive();
    } else {
      startLive();
    }
  }

  function load() {
    if (inFlight) {
      return;
    }
    inFlight = true;

    if (isPlaceholder(token)) {
      apply(demoMttr(), demoAudit(), demoStageCounts(), "demo");
      inFlight = false;
      schedule();
      return;
    }

    Promise.all([
      fetchPipe(config.MTTR_ENDPOINT || "/v0/pipes/mttr_trend.json"),
      fetchPipe(config.POLICY_AUDIT_ENDPOINT || "/v0/pipes/policy_audit.json"),
      fetchPipe(config.STAGE_COUNTS_ENDPOINT || "/v0/pipes/stage_counts.json")
    ]).then(function (results) {
      var rows = results[0] || [];
      var auditRows = results[1] || [];
      var stageRows = results[2] || [];
      if (rows.length === 0 && auditRows.length === 0 && stageRows.length === 0) {
        apply(demoMttr(), demoAudit(), demoStageCounts(), "demo");
      } else {
        apply(rows, auditRows, stageRows, "live");
      }
    }).catch(function () {
      // No console error: the dashboard falls back and says so in the UI.
      apply(demoMttr(), demoAudit(), demoStageCounts(), "demo");
    }).then(function () {
      inFlight = false;
      // The live window is a budget, not a mode: it expires on its own.
      if (live && Date.now() >= liveUntil) {
        stopLive();
        return;
      }
      schedule();
    });
  }

  // Pipelines: live GitHub Actions runs. The repository is public, so the REST API
  // answers without a token and sends Access-Control-Allow-Origin: *. The
  // unauthenticated limit is 60 requests per hour per IP, so this poller has its own
  // slow cadence and deliberately ignores the Watch live window: at 5s it would
  // exhaust the limit in five minutes. It backs off when the budget runs low.
  var runsTimer = null;
  var runsInFlight = false;
  var runsBackoffUntil = 0;
  var runsPage = 1;
  var runsPageCount = 1;
  var runsTotal = 0;
  var runsCache = {};
  // Every page is one request against the 60/hour budget, so pages are kept once
  // fetched and re-viewing them costs nothing. The bound stops a long session from
  // holding the whole history in memory.
  var MAX_CACHED_PAGES = 20;

  function statusClass(run) {
    if (run.status !== "completed") {
      return "status-dot--warning";
    }
    if (run.conclusion === "success") {
      return "status-dot--success";
    }
    if (run.conclusion === "failure" || run.conclusion === "timed_out") {
      return "status-dot--danger";
    }
    return "run-status--idle";
  }

  function statusLabel(run) {
    if (run.status !== "completed") {
      return run.status === "queued" ? "queued" : "running";
    }
    return String(run.conclusion || "completed").replace(/_/g, " ");
  }

  function formatDuration(run) {
    var start = new Date(run.run_started_at || run.created_at).getTime();
    if (Number.isNaN(start)) {
      return "--";
    }
    var end = run.status === "completed" ? new Date(run.updated_at).getTime() : Date.now();
    if (Number.isNaN(end) || end < start) {
      return "--";
    }
    var seconds = Math.round((end - start) / 1000);
    if (seconds < 60) {
      return seconds + "s";
    }
    var minutes = Math.floor(seconds / 60);
    var rest = seconds % 60;
    if (minutes < 60) {
      return rest ? minutes + "m " + rest + "s" : minutes + "m";
    }
    return Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";
  }

  function formatStarted(run) {
    var date = new Date(String(run.created_at || ""));
    if (Number.isNaN(date.getTime())) {
      return "--";
    }
    var today = new Date().toISOString().slice(0, 10);
    return date.toISOString().slice(0, 10) === today
      ? date.toISOString().slice(11, 19) + "Z"
      : date.toISOString().slice(5, 16).replace("T", " ") + "Z";
  }

  function renderRuns(runs) {
    if (!el.pipelinesBody) {
      return;
    }
    clear(el.pipelinesBody);
    if (!runs || runs.length === 0) {
      var emptyRow = document.createElement("tr");
      var emptyCell = document.createElement("td");
      emptyCell.colSpan = 4;
      emptyCell.className = "table-empty";
      emptyCell.textContent = "No runs reported";
      emptyRow.appendChild(emptyCell);
      el.pipelinesBody.appendChild(emptyRow);
      el.pipelinesCount.textContent = "0 runs";
      return;
    }

    var active = 0;
    runs.forEach(function (run) {
      var row = document.createElement("tr");

      var name = document.createElement("td");
      name.textContent = run.name || "workflow";
      row.appendChild(name);

      var status = document.createElement("td");
      var wrap = document.createElement("span");
      wrap.className = "run-status";
      var dot = document.createElement("span");
      dot.className = "status-dot " + statusClass(run);
      dot.setAttribute("aria-hidden", "true");
      var label = document.createElement("span");
      label.textContent = statusLabel(run);
      wrap.appendChild(dot);
      wrap.appendChild(label);
      status.appendChild(wrap);
      row.appendChild(status);

      var started = document.createElement("td");
      started.textContent = formatStarted(run);
      row.appendChild(started);

      var duration = document.createElement("td");
      duration.className = "num";
      duration.textContent = formatDuration(run);
      row.appendChild(duration);

      if (run.status !== "completed") {
        active += 1;
      }
      el.pipelinesBody.appendChild(row);
    });

    el.pipelinesCount.textContent = active
      ? active + (active === 1 ? " run in flight" : " runs in flight")
      : runs.length + " recent runs";
  }

  // GitHub exposes Link through Access-Control-Expose-Headers, so the last page
  // comes from rel="last" and is not guessed from total_count.
  function lastPageFromLink(header) {
    if (!header) {
      return null;
    }
    var match = /[?&]page=(\d+)[^>]*>;\s*rel="last"/.exec(header);
    return match ? Number(match[1]) : null;
  }

  function fetchRuns(page) {
    var url = "https://api.github.com/repos/" + repo + "/actions/runs?per_page=" +
      ACTIONS_PAGE_SIZE + "&page=" + page;
    return fetch(url, {
      cache: "no-store",
      headers: { Accept: "application/vnd.github+json" }
    }).then(function (response) {
      var remaining = Number(response.headers.get("X-RateLimit-Remaining"));
      if (!Number.isNaN(remaining) && remaining <= 5) {
        runsBackoffUntil = Date.now() + 600000;
      }
      if (response.status === 403 || response.status === 429) {
        throw new Error("rate limited");
      }
      if (!response.ok) {
        throw new Error("GitHub " + response.status);
      }
      var linkedLast = lastPageFromLink(response.headers.get("Link"));
      return response.json().then(function (body) {
        var total = Number(body.total_count) || 0;
        // Fallback only: Link is exposed by CORS and is authoritative. This endpoint
        // paginates past 1000 results, so no artificial ceiling is applied.
        var computed = Math.max(1, Math.ceil(total / ACTIONS_PAGE_SIZE));
        return {
          runs: Array.isArray(body.workflow_runs) ? body.workflow_runs : [],
          total: total,
          lastPage: linkedLast || computed
        };
      });
    });
  }

  function renderPager() {
    if (!el.pipelinesPage) {
      return;
    }
    el.pipelinesPage.textContent = "Page " + runsPage + " of " + runsPageCount +
      (runsTotal ? " · " + runsTotal + " runs" : "");
    if (el.pipelinesPrev) {
      el.pipelinesPrev.disabled = runsPage <= 1;
    }
    if (el.pipelinesNext) {
      el.pipelinesNext.disabled = runsPage >= runsPageCount;
    }
  }

  function applyRunsPage(payload) {
    renderRuns(payload.runs);
    renderPager();
  }

  function setRunsNote(text) {
    if (el.pipelinesNote) {
      el.pipelinesNote.textContent = text;
    }
  }

  var RUNS_NOTE = "GitHub Actions runs from the public API. Page 1 refreshes every " +
    Math.round(ACTIONS_REFRESH_MS / 1000) +
    "s; other pages load on demand inside the 60 requests per hour budget.";

  function loadRuns(page, force) {
    if (!repo || !el.pipelinesBody) {
      return;
    }
    var target = page || 1;

    if (!force && runsCache[target]) {
      runsPage = target;
      applyRunsPage(runsCache[target]);
      setRunsNote(RUNS_NOTE);
      return;
    }

    if (runsInFlight) {
      return;
    }
    if (Date.now() < runsBackoffUntil) {
      setRunsNote("GitHub API budget is low. Runs resume when the hourly window resets.");
      scheduleRuns();
      return;
    }

    runsInFlight = true;
    fetchRuns(target).then(function (result) {
      var payload = { runs: result.runs, total: result.total, lastPage: result.lastPage };
      var keys = Object.keys(runsCache);
      if (keys.length >= MAX_CACHED_PAGES) {
        runsCache = {};
      }
      runsCache[target] = payload;
      runsPage = target;
      runsPageCount = result.lastPage;
      runsTotal = result.total;
      applyRunsPage(payload);
      setRunsNote(RUNS_NOTE);
    }).catch(function (error) {
      setRunsNote(String(error.message) === "rate limited"
        ? "GitHub API rate limit reached. Runs resume when the hourly window resets."
        : "GitHub Actions runs unavailable. The event stream is unaffected.");
    }).then(function () {
      runsInFlight = false;
      scheduleRuns();
    });
  }

  function goToPage(page) {
    if (page < 1 || page > runsPageCount) {
      return;
    }
    loadRuns(page, false);
  }

  function scheduleRuns() {
    if (runsTimer !== null) {
      window.clearTimeout(runsTimer);
    }
    if (document.hidden) {
      runsTimer = null;
      return;
    }
    runsTimer = window.setTimeout(function () {
      // Only page 1 is live. Deeper pages are history: refreshing them would spend
      // the hourly budget on data that cannot change, so the poller idles there.
      if (runsPage === 1) {
        loadRuns(1, true);
      } else {
        scheduleRuns();
      }
    }, ACTIONS_REFRESH_MS);
  }

  if (el.pipelinesPrev) {
    el.pipelinesPrev.addEventListener("click", function () {
      goToPage(runsPage - 1);
    });
  }
  if (el.pipelinesNext) {
    el.pipelinesNext.addEventListener("click", function () {
      goToPage(runsPage + 1);
    });
  }

  if (el.liveToggle) {
    el.liveToggle.addEventListener("click", toggleLive);
  }

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
      if (runsTimer !== null) {
        window.clearTimeout(runsTimer);
        runsTimer = null;
      }
      return;
    }
    load();
    loadRuns(runsPage, true);
  });

  setLiveButton();
  load();
  loadRuns(1, true);
}());
