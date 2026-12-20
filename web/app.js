"use strict";

const byId = id => document.getElementById(id);
const repo = "femmynuppu/android-gki-build";
const github = "https://github.com/" + repo;
const api = "https://api.github.com/repos/" + repo;
const runs = api + "/actions/workflows/manual-6.12.38.yml/runs?branch=main&event=workflow_dispatch&per_page=30";
const workflow = github + "/actions/workflows/manual-6.12.38.yml";
const statusText = {
  success: "Passed", failure: "Failed", cancelled: "Cancelled", queued: "Queued",
  in_progress: "Building", waiting: "Waiting", pending: "Pending",
  timed_out: "Timed out", action_required: "Needs attention", skipped: "Skipped",
};

function element(tag, text, css) {
  const item = document.createElement(tag);
  if (text) item.textContent = text;
  if (css) item.className = css;
  return item;
}

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  svg.setAttribute("class", "i");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#" + name);
  svg.append(use);
  return svg;
}

async function json(url) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 12000);
  try {
    const result = await fetch(url, { signal: ctrl.signal, cache: "no-cache", credentials: "omit" });
    if (!result.ok) {
      throw new Error([403, 429].includes(result.status) ? "limit" : "unavailable");
    }
    return await result.json();
  } finally {
    clearTimeout(timer);
  }
}

const theme = byId("theme");
function syncTheme() {
  const light = document.documentElement.dataset.theme === "light";
  const title = light ? "Switch to dark theme" : "Switch to light theme";
  theme.setAttribute("aria-label", title);
  theme.title = title;
  document.querySelector('meta[name="theme-color"]').content = light ? "#f7f8ef" : "#10110f";
}
theme.addEventListener("click", () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  try { localStorage.setItem("gki-theme", root.dataset.theme); } catch { /* In-memory preference. */ }
  syncTheme();
});
syncTheme();
theme.hidden = false;

async function copy(node, message, label) {
  message.textContent = "";
  try {
    await navigator.clipboard.writeText(node.textContent);
    message.textContent = label + " copied";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(node);
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    message.textContent = "Selected. Use Copy on your device.";
  }
}

let selected;
function setMode() {
  const plan = document.querySelector('input[name="mode"]:checked').value === "plan";
  byId("mode-hint").textContent = plan
    ? "Check the preset on GitHub without compiling. The script waits for the plan and saves no files."
    : "Run from your clone with Python 3.10+ and GitHub CLI. The script checks every download.";
  byId("command").textContent = "python3 scripts/build-manual.py --target " + selected.target +
    (plan ? " --plan --watch" : " --download ./out");
  byId("copy-result").textContent = "";
}

function selectTarget(row, button) {
  selected = row;
  const [android, kernel] = row.target.split("-");
  for (const other of byId("versions").children) other.setAttribute("aria-pressed", String(button === other));
  byId("target-label").textContent = "Android " + android.slice(7) + " / " + row.profile + " / ARM64";
  byId("release").textContent = kernel;
  byId("target-details").textContent = row.profile === "KMI Bypass"
    ? "4 KiB pages, BakaSU and SUSFS. Includes BBRv3, extra ZRAM codecs, Baseband Guard, NoMount and VPNHide."
    : "BakaSU and SUSFS on the " + row.patch + " source branch" +
      (row.revision ? " (" + row.revision + ")" : "") +
      ". Check the reported page size and device compatibility before installing.";
  setMode();
  byId("config").hidden = false;
}

async function loadTargets() {
  const versions = byId("versions");
  const message = byId("version-message");
  versions.setAttribute("aria-busy", "true");
  byId("config").hidden = true;
  byId("retry-targets").hidden = true;
  versions.replaceChildren();
  message.hidden = false;
  message.textContent = "Loading build targets…";
  try {
    const rows = await json("build-targets.json");
    if (!Array.isArray(rows) || !rows.every(row =>
      /^android1[2-6]-[56]\.\d+\.\d+$/.test(row.target) && /^\d{4}-\d{2}$/.test(row.patch) &&
      ["Standard", "KMI Bypass"].includes(row.profile))) throw new Error("invalid");
    if (!rows.length) {
      message.textContent = "No presets are listed. Open Actions for the custom workflow.";
      byId("retry-targets").hidden = false;
      return;
    }
    for (const row of rows) {
      const [android, kernel] = row.target.split("-");
      const button = element("button", "", "target");
      button.type = "button";
      const marker = element("span", "", "selector");
      marker.setAttribute("aria-hidden", "true");
      button.append(element("span", "Android " + android.slice(7)), element("span", kernel),
                    element("span", row.patch), marker);
      button.addEventListener("click", () => selectTarget(row, button));
      versions.append(button);
    }
    selectTarget(rows[0], versions.firstElementChild);
    message.hidden = true;
  } catch {
    message.textContent = "Could not load the presets. Reload them or use the build guide.";
    byId("retry-targets").hidden = false;
  } finally {
    versions.setAttribute("aria-busy", "false");
  }
}
byId("retry-targets").addEventListener("click", loadTargets);
byId("copy-command").addEventListener("click", () => copy(byId("command"), byId("copy-result"), "Command"));
document.querySelectorAll('input[name="mode"]').forEach(el => el.addEventListener("change", setMode));

function stamp(value) {
  return new Date(value).toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    timeZone: "UTC", timeZoneName: "short",
  });
}

function describe(row) {
  if (row.display_title.startsWith("GKI 6.12.38 · Android 16")) return "Android 16 / 6.12.38";
  const target = row.display_title.split(" · ")[1];
  if (target === "all") return "All five targets";
  return target.replace(/^android(\d+)-/, "Android $1 / ");
}

function showRecent(row) {
  const recent = byId("recent");
  recent.href = github + "/actions/runs/" + row.id;
  const status = row.conclusion || row.status;
  const state = element("strong", statusText[status] || "View run");
  state.dataset.status = status;
  recent.replaceChildren(state, element("span", describe(row) + " · Run #" + row.run_number));
}

function fileRow(item, title, label, run) {
  const row = element("div", "", "package");
  const desc = element("div");
  const link = element("a", title);
  link.href = github + "/actions/runs/" + run.id + "/artifacts/" + item.id;
  link.prepend(icon("down"));
  link.setAttribute("aria-label", "Download " + item.name + " from GitHub Actions");
  desc.append(link, element("p", label));
  const digest = element("div", "", "digest");
  const content = element("div");
  const value = element("code", item.digest.slice(7));
  const notice = element("small", "SHA-256");
  notice.setAttribute("role", "status");
  const button = element("button");
  button.append(icon("copy"));
  button.title = "Copy SHA-256 for " + title;
  button.setAttribute("aria-label", "Copy SHA-256 for " + item.name);
  button.addEventListener("click", () => copy(value, notice, "SHA-256"));
  content.append(notice, value);
  digest.append(content, button);
  row.append(desc, element("span", (item.size_in_bytes / 1048576).toFixed(2) + " MiB", "mono"), digest);
  return row;
}

// A re-run may preserve earlier ZIPs. Match each installer to the latest
// specifications for its target, including a re-run of only the verification job.
function packageSet(items) {
  const reports = new Map();
  for (const item of items) {
    const match = /^Specifications-(android1[2-6])-([56]\.\d+)\.(\d+)-\d{4}-\d\d(-KMI-Bypass)?-attempt-(\d+)$/.exec(item.name);
    if (!match) continue;
    const [, android, family, sub, suffix, attempt] = match;
    const key = android + "-" + family + "-" + sub + (suffix || "");
    if ((reports.get(key)?.attempt || 0) < Number(attempt)) {
      reports.set(key, {item, attempt: Number(attempt), version: family + "." + sub});
    }
  }
  const files = [];
  for (const [key, report] of reports) {
    const prefix = "BakaSU_kernel-" + key + (report.attempt > 1 ? "-attempt-" + report.attempt : "");
    const installer = items.find(a => a.name === prefix + "-AnyKernel3");
    const evidence = items.find(a => a.name === prefix + "-BuildEvidence");
    if (!installer) continue;
    const release = reports.size > 1 ? " " + report.version : "";
    files.push([installer, "AnyKernel3" + release, "Installer ZIP with the ARM64 Image"]);
    files.push([report.item, "Specifications" + release, "Build report, JSON and configuration"]);
    if (evidence) files.push([evidence, "BuildEvidence" + release, "Verification files and test logs"]);
  }
  return files;
}

async function loadRuns() {
  const refresh = byId("refresh");
  const results = byId("results");
  const status = byId("result-status");
  const table = byId("artifacts");
  const recent = byId("recent");
  if (refresh.disabled) return;
  refresh.disabled = true;
  refresh.hidden = false;
  results.setAttribute("aria-busy", "true");
  recent.href = workflow;
  recent.textContent = "Checking GitHub…";
  byId("updated").textContent = "";
  table.replaceChildren();
  status.hidden = false;
  status.textContent = "Looking up the last successful build…";
  let hasRun = false;
  try {
    const response = await json(runs);
    if (!Array.isArray(response.workflow_runs)) throw new Error("invalid");
    const builds = response.workflow_runs.filter(row => Number.isSafeInteger(row.id) &&
      row.head_branch === "main" && typeof row.display_title === "string" &&
      (/^GKI · (android1[2-6]-[56]\.\d+\.\d+|all) · build · main$/.test(row.display_title) ||
       row.display_title.startsWith("GKI 6.12.38 · Android 16")));
    if (!builds.length) {
      recent.textContent = "No recent kernel builds";
      status.textContent = "No builds in the latest runs. Open the run history to check older packages.";
      return;
    }
    showRecent(builds[0]);
    hasRun = true;
    const success = builds.find(row => row.status === "completed" && row.conclusion === "success");
    if (!success) {
      status.textContent = "No successful build in the latest runs. Check the run log for details.";
      return;
    }
    const data = await json(api + "/actions/runs/" + success.id + "/artifacts?per_page=100");
    if (!Array.isArray(data.artifacts)) throw new Error("invalid");
    const files = packageSet(data.artifacts.filter(item =>
      !item.expired && Number.isSafeInteger(item.id) && item.size_in_bytes > 0 &&
      /^sha256:[0-9a-f]{64}$/.test(item.digest)));
    if (!files.length) {
      status.textContent = "The latest successful run has no complete, unexpired package. Start a new build or check older runs.";
      return;
    }
    const meta = element("div", "", "art-meta");
    const link = element("a", describe(success) + " · Run #" + success.run_number, "text-link");
    link.href = github + "/actions/runs/" + success.id;
    meta.append(link, element("span", success.head_sha.slice(0, 8) + " / " + stamp(success.updated_at), "mono"));
    table.append(meta);
    for (const [item, title, label] of files) table.append(fileRow(item, title, label, success));
    status.hidden = true;
    byId("updated").textContent = "Checked " + stamp(Date.now());
  } catch (error) {
    if (!hasRun) recent.textContent = "See build status on GitHub";
    status.textContent = error.message === "limit"
      ? "GitHub limited the requests from this connection. Try again later or open the run history."
      : "GitHub data is unavailable. Check your connection and refresh, or open the run history.";
  } finally {
    results.setAttribute("aria-busy", "false");
    refresh.disabled = false;
  }
}
byId("refresh").addEventListener("click", loadRuns);
loadTargets();
loadRuns();
