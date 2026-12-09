const button = document.getElementById("refresh");
const allButton = document.getElementById("all");
const themePicker = document.getElementById("theme-picker"), themeBtn = document.getElementById("theme");
const themeLabel = themeBtn.querySelector(".sel-label"), themeMenu = document.getElementById("theme-menu");
const themeOpts = [...themeMenu.querySelectorAll(".sel-opt")];
const THEMES = ["auto", "light", "dark"];
const t = reportT;
const langButton = document.getElementById("lang");
const tabButtons = [...document.querySelectorAll(".tab[data-tab]")];
const panelCli = document.getElementById("panel-cli");
const panelPlugins = document.getElementById("panel-plugins");
const panelSkills = document.getElementById("panel-skills");
const pluginsTabCount = document.getElementById("plugins-tab-count");
const skillsTabCount = document.getElementById("skills-tab-count");
const VALID_TABS = ["cli", "plugins", "skills"];
const confirmDlg = document.getElementById("plugin-confirm");
const dlgTitle = document.getElementById("dlg-title");
const dlgBody = document.getElementById("dlg-body");
const dlgCancel = document.getElementById("dlg-cancel");
const dlgOk = document.getElementById("dlg-ok");
let updatedAt = __UPDATED__;
let activeTab = "cli";
try {
  const hash = location.hash.replace(/^#/, "");
  const saved = sessionStorage.getItem("ai-cli-version-tab");
  if (VALID_TABS.includes(hash)) activeTab = hash;
  else if (VALID_TABS.includes(saved)) activeTab = saved;
} catch (e) {}
// Refreshes in flight. Each job is its own object, so when two refreshes overlap (the
// plugin and skills tabs on startup, or two CLI checks) the first to finish cannot
// unlock the buttons while the other still runs.
const activeJobs = new Set();
const refreshFailed = {cli: false, plugins: false, skills: false};  // Refresh reads Retry per tab
const refreshing = () => activeJobs.size > 0;
const tabRefreshing = tab => [...activeJobs].some(job => job.tab === tab);
let theme = "auto";  // Auto follows the OS; the choice is kept per browser
try { theme = localStorage.getItem("ai-cli-version-theme") || "auto"; } catch (e) {}
// The value is spliced into the report's HTML, so only a known name may pass.
if (!THEMES.includes(theme)) theme = "auto";
const setThemeMenuOpen = open => {
  themeMenu.hidden = !open;
  themeBtn.setAttribute("aria-expanded", String(open));
};
const syncThemePicker = () => {
  themeLabel.textContent = t(theme);
  for (const opt of themeOpts) opt.setAttribute("aria-selected", String(opt.dataset.themeValue === theme));
};
const applyLang = doc => {
  const lang = document.documentElement.dataset.lang;
  doc.documentElement.dataset.lang = lang;
  doc.documentElement.lang = lang === "zh" ? "zh-Hant" : "en";
};
const refreshLabel = () => {
  const running = tabRefreshing(activeTab);
  button.querySelector("span").textContent = running ? t("refreshing") : refreshFailed[activeTab] ? t("retry") : t("refresh");
  button.classList.toggle("is-busy", running);
};
const labels = () => {
  applyLang(document);
  langButton.innerHTML = __GLOBE__ + "<span>" + t("language_target") + "</span>";
  langButton.setAttribute("aria-label", t("language_aria"));
  themeBtn.setAttribute("aria-label", t("theme"));
  themeMenu.setAttribute("aria-label", t("theme"));
  for (const opt of themeOpts) opt.querySelector("span").textContent = t(opt.dataset.themeValue);
  syncThemePicker();
  refreshLabel();
};
window.addEventListener("reportlanguagechange", () => {
  labels(); stamp(updatedAt); syncButtons();
  document.querySelectorAll(".acv-err").forEach(el => {
    if (el.dataset.tool && failures[el.dataset.tool]) el.textContent = t("update_failed") + failures[el.dataset.tool];
  });
  const sSearch = document.getElementById("skills-search");
  if (sSearch) {
    sSearch.placeholder = t("skills_search_placeholder");
    sSearch.setAttribute("aria-label", t("skills_search_placeholder"));
  }
  renderResultsBanner("plugin");
  renderResultsBanner("skill");
});
labels();
const SKELETON = __SKELETON__;
const applyTheme = doc => {
  if (theme === "auto") delete doc.documentElement.dataset.theme;
  else doc.documentElement.dataset.theme = theme;
};
const setTab = tab => {
  activeTab = VALID_TABS.includes(tab) ? tab : "cli";
  try { sessionStorage.setItem("ai-cli-version-tab", activeTab); } catch (e) {}
  for (const btn of tabButtons) {
    btn.setAttribute("aria-selected", String(btn.dataset.tab === activeTab));
  }
  if (panelCli) panelCli.hidden = activeTab !== "cli";
  if (panelPlugins) panelPlugins.hidden = activeTab !== "plugins";
  if (panelSkills) panelSkills.hidden = activeTab !== "skills";
  syncButtons();
};
for (const btn of tabButtons) {
  btn.onclick = () => setTab(btn.dataset.tab);
  btn.onkeydown = e => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const idx = tabButtons.indexOf(btn);
    const next = tabButtons[(idx + (e.key === "ArrowRight" ? 1 : -1) + tabButtons.length) % tabButtons.length];
    setTab(next.dataset.tab);
    next.focus();
  };
}
// Puts a freshly fetched page's CLI panel into #panel-cli, keeping tabs and #panel-plugins.
const showCli = html => {
  const parsed = new DOMParser().parseFromString(html, "text/html");
  const fresh = parsed.querySelector("#panel-cli") || parsed.querySelector("main");
  if (fresh && panelCli) {
    panelCli.innerHTML = fresh.innerHTML;
  }
  decorate(document);
  return Promise.resolve(document);
};
applyTheme(document);
themeBtn.onclick = () => setThemeMenuOpen(themeMenu.hidden);
for (const opt of themeOpts) {
  opt.onclick = () => {
    theme = THEMES.includes(opt.dataset.themeValue) ? opt.dataset.themeValue : "auto";
    try { localStorage.setItem("ai-cli-version-theme", theme); } catch (e) {}
    applyTheme(document);
    syncThemePicker();
    setThemeMenuOpen(false);
    themeBtn.focus();
  };
}
themePicker.onkeydown = e => {
  if (e.key === "Escape" && !themeMenu.hidden) {
    setThemeMenuOpen(false);
    themeBtn.focus();
    return;
  }
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  e.preventDefault();
  if (themeMenu.hidden) setThemeMenuOpen(true);
  const cur = themeOpts.indexOf(document.activeElement), step = e.key === "ArrowDown" ? 1 : -1;
  const base = cur === -1 ? Math.max(0, themeOpts.findIndex(o => o.dataset.themeValue === theme)) : cur;
  themeOpts[(base + step + themeOpts.length) % themeOpts.length].focus();
};
document.addEventListener("pointerdown", e => {
  if (!themeMenu.hidden && !themePicker.contains(e.target)) setThemeMenuOpen(false);
});
const stamp = ms => {  // when the shown report was written, in local time
  updatedAt = ms;
  const d = new Date(ms), p = n => String(n).padStart(2, "0");
  const line = document.querySelector("main > p.top");
  if (line) line.textContent = (ms ? t("updated") + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " +
    p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds()) + " · " : "") + "ai-cli-version __VERSION__";
};
stamp(__UPDATED__);
// Last update error per CLI tool, shown on its row again after the re-check.
const failures = {};
// shortcut: queued clicks live in this tab; use a server queue if they must survive reload.
const queue = [], pending = new Set();
let updating = false, current = "";
let inventoryUpdating = false;  // a plugin or skill update batch is running
let pluginMap = new Map();
let skillMap = new Map();
let pendingConfirm = null;
let pendingManualCmd = "";
const PLUGIN_AGENTS = ["claude", "codex", "agy"];
const AGENT_NAMES = {claude: "Claude Code", codex: "Codex", agy: "Antigravity"};
const isLocked = () => refreshing() || updating || inventoryUpdating;

// The plugin and skills tabs share one update flow; this says where each one differs.
// `results` and `summary` keep the last batch's outcome, shown again after a re-render.
const INVENTORY = {
  plugin: {
    panel: panelPlugins, tabCount: pluginsTabCount, bannerId: "plugin-result-banner",
    updatePath: "/plugins/update", progressTag: "__plugins__",
    runningText: "confirm_running", summaryText: "plugins_result_summary",
    rowAttr: "data-plugin-row", versionCell: ".plugin-ver-cell", actionCell: ".plugin-act-cell",
    idOf: item => item.key, decorate: () => decoratePlugins(),
    results: new Map(), summary: null, revision: -1,
  },
  skill: {
    panel: panelSkills, tabCount: skillsTabCount, bannerId: "skill-result-banner",
    updatePath: "/skills/update", progressTag: "__skills__",
    runningText: "skills_updating", summaryText: "skills_result_summary",
    rowAttr: "data-skill-row", versionCell: ".skill-name-cell", actionCell: ".skill-act-cell",
    idOf: item => item.key, decorate: () => decorateSkills(),
    results: new Map(), summary: null, revision: -1,
  },
};
const UPDATE_SUMMARY_KEY = "ai-cli-version-restarted-update";

const outdatedPluginKeys = () => [...pluginMap.values()]
  .filter(p => p.updatable && p.update_status === "update_available")
  .map(p => p.key);
const outdatedSkillKeys = () => [...skillMap.values()]
  .filter(s => s.updatable && s.update_status === "update_available")
  .map(s => s.key || s.name);

// While updates run, the same button cancels the ones not started yet; the running one
// always finishes, since stopping an installer halfway could leave a broken install.
const syncButtons = () => {
  const locked = isLocked();
  refreshLabel();
  button.disabled = locked;
  if (activeTab === "plugins") {
    const keys = outdatedPluginKeys();
    allButton.hidden = keys.length === 0;
    allButton.disabled = locked;
    allButton.textContent = inventoryUpdating ? t("updating") : t("plugins_update_all", {count: keys.length});
  } else if (activeTab === "skills") {
    const keys = outdatedSkillKeys();
    allButton.hidden = keys.length === 0;
    allButton.disabled = locked;
    allButton.textContent = inventoryUpdating ? t("updating") : t("skills_update_all", {count: keys.length});
  } else {
    const rows = [...document.querySelectorAll("tr[data-tool]")];
    allButton.hidden = rows.length < 2 && !queue.length;
    allButton.disabled = refreshing() || inventoryUpdating || (updating && !queue.length);
    allButton.textContent = !updating ? t("update_all", {count: rows.length}) :
      queue.length ? t("cancel_queued", {count: queue.length}) : t("finishing");
  }
  // While updates run, only a queued row's button works, and it cancels just that tool;
  // the running row and rows outside the queue stay disabled until the queue ends.
  document.querySelectorAll("button.acv-up").forEach(b => {
    const tool = b.dataset.tool, queued = pending.has(tool) && tool !== current;
    b.disabled = refreshing() || inventoryUpdating || (updating && !queued);
    if (queued) b.textContent = t("queued_cancel");
    else if (tool === current) b.textContent = t("updating");
    else b.textContent = failures[tool] ? t("retry") : t("update");
  });
  document.querySelectorAll("button.plg-up").forEach(b => {
    b.disabled = locked;
  });
};
// Runs `work` (a function returning a promise) as a refresh of `tab`. A failure calls
// onError and leaves that tab's Refresh button reading Retry.
const runRefresh = (tab, work, onError) => {
  const job = {tab};
  activeJobs.add(job);
  syncButtons();
  return Promise.resolve().then(work)
    .then(ok => { refreshFailed[tab] = ok === false; }, e => { refreshFailed[tab] = true; onError(e); })
    .finally(() => { activeJobs.delete(job); syncButtons(); });
};
const ROW_CSS = ".acv-up{margin-left:8px;padding:2px 12px;border:0;border-radius:4px;" +
  "font:inherit;font-weight:400;background:var(--accent);color:var(--card);" +
  "cursor:pointer}.acv-up:disabled{opacity:.6;cursor:default}" +
  ".acv-err{color:var(--bad);margin-top:4px}" +
  ".acv-run{color:var(--muted);margin-top:4px;max-width:420px;" +
  "overflow:hidden;text-overflow:ellipsis;white-space:nowrap}";
// Adds an Update button to each row with an update that has none yet, plus Update all
// when there are two or more. Only the tool name goes to the server, which looks up the
// updater itself. Runs again after a row is swapped in.
const decorate = doc => {
  if (!doc.getElementById("acv-style")) {
    const style = doc.createElement("style");
    style.id = "acv-style";
    style.textContent = ROW_CSS;
    doc.head.appendChild(style);
  }
  for (const row of doc.querySelectorAll("tr[data-row]")) {
    if (failures[row.dataset.row]) row.dataset.tool = row.dataset.row;
  }
  const rows = [...doc.querySelectorAll("tr[data-tool]")];
  for (const row of rows) {
    if (row.querySelector("button.acv-up")) continue;
    const tool = row.dataset.tool, cell = row.lastElementChild;
    const up = doc.createElement("button");
    up.className = "acv-up";
    up.dataset.tool = tool;
    up.textContent = pending.has(tool) && tool !== current ? t("queued_cancel") :
      failures[tool] ? t("retry") : t("update");
    up.onclick = () => pending.has(tool) && tool !== current ? cancelQueued([tool]) :
      enqueueTools([tool]);
    (cell.querySelector("code") || cell.firstElementChild || cell).after(up);
    if (failures[tool]) {
      const err = doc.createElement("div");
      err.className = "acv-err";
      err.dataset.tool = tool;
      err.textContent = t("update_failed") + failures[tool];
      cell.appendChild(err);
    }
  }
  syncButtons();
};

// A new element holding plain text, so server or error strings are never parsed as HTML.
const textEl = (tag, className, text) => {
  const el = document.createElement(tag);
  if (className) el.className = className;
  el.textContent = text;
  return el;
};
const readJson = id => {
  try { return JSON.parse(document.getElementById(id)?.textContent || "{}"); } catch (e) { return {}; }
};

const renderResultsBanner = kind => {
  const inv = INVENTORY[kind], banner = document.getElementById(inv.bannerId);
  if (!banner) return;
  const s = inv.summary;
  banner.hidden = !s;
  if (!s) {
    banner.textContent = "";
    return;
  }
  if (s.running) {
    banner.className = "summary muted plugin-result-banner";
    banner.textContent = t(inv.runningText) + (s.seconds == null ? "" :
      " (" + s.seconds + "s" + (s.line ? " · " + s.line : "") + ")");
    return;
  }
  banner.className = "summary " + (s.ok ? "ok" : "bad") + " plugin-result-banner";
  banner.textContent = t(inv.summaryText, {ok: s.okCount, total: s.total, changed: s.changed});
  if (s.error) banner.appendChild(textEl("div", "acv-err", t("update_failed") + s.error));
  if (s.reportError) {
    banner.appendChild(textEl("div", "", t("inventory_report_error", {error: s.reportError})));
  }
  if (s.restarting) banner.appendChild(textEl("div", "", t("reports_restarting")));
  for (const report of s.invalidatedReports) {
    banner.appendChild(textEl("div", "", t("report_stale_" + report)));
  }
};

// Shows the last batch's before -> after version, or its error, on each re-rendered row.
const annotateResults = kind => {
  const inv = INVENTORY[kind];
  inv.panel.querySelectorAll("[data-update-result]").forEach(el => el.remove());
  for (const [id, res] of inv.results) {
    const row = inv.panel.querySelector("tr[" + inv.rowAttr + '="' + CSS.escape(id) + '"]');
    if (!row) continue;
    const verCell = row.querySelector(inv.versionCell), actCell = row.querySelector(inv.actionCell);
    if (verCell && res.ok) {
      const note = textEl("div", res.changed ? "plugin-ver-diff" : "plugin-ver-same", res.changed
        ? res.before_version + " → " + res.after_version
        : res.before_version + " (" + t("plugins_unchanged") + ")");
      note.dataset.updateResult = "";
      verCell.appendChild(note);
    }
    if (actCell && !res.ok && res.error) {
      const note = textEl("div", "acv-err", t("update_failed") + res.error);
      note.dataset.updateResult = "";
      actCell.appendChild(note);
    }
  }
};

// Puts the panel, tab count and timestamp from a server answer on the page.
const showInventory = (kind, res) => {
  const inv = INVENTORY[kind];
  if (typeof res.revision !== "number" || res.revision < inv.revision) return false;
  inv.revision = res.revision;
  if (res.html && inv.panel) inv.panel.innerHTML = res.html;
  if (inv.tabCount && typeof res.count === "number") inv.tabCount.textContent = String(res.count);
  if (res.written) stamp(Number(res.written));
  return true;
};
const forgetResults = kind => {
  INVENTORY[kind].results = new Map();
  INVENTORY[kind].summary = null;
};

const decoratePlugins = () => {
  const data = readJson("plugins-data");
  pluginMap = new Map((data.groups || []).filter(g => !pluginSlot(g.agent)?.hasAttribute("data-refresh-error"))
    .flatMap(g => (g.plugins || []).map(p => [p.key, p])));
  if (!panelPlugins) return;
  panelPlugins.querySelectorAll(".plugin-static-cmd").forEach(el => { el.hidden = true; });
  panelPlugins.querySelectorAll("button.plg-row-up").forEach(btn => {
    btn.hidden = false;
    btn.onclick = () => openPluginConfirm([btn.dataset.pluginKey]);
  });
  panelPlugins.querySelectorAll("button.plg-group-up").forEach(btn => {
    btn.hidden = false;
    btn.onclick = () => {
      const keys = outdatedPluginKeys().filter(key => pluginMap.get(key).agent === btn.dataset.agent);
      if (keys.length) openPluginConfirm(keys);
    };
  });
  annotateResults("plugin");
  renderResultsBanner("plugin");
  syncButtons();
};

const decorateSkills = () => {
  skillMap = new Map((readJson("skills-data").skills || []).map(s => [s.key || s.name, s]));
  if (!panelSkills) return;
  panelSkills.querySelectorAll(".plugin-static-cmd").forEach(el => { el.hidden = true; });
  panelSkills.querySelectorAll("button.skl-row-up").forEach(btn => {
    btn.hidden = false;
    btn.onclick = () => openSkillConfirm([btn.dataset.skillKey]);
  });
  annotateResults("skill");
  renderResultsBanner("skill");
  syncButtons();
};

// Confirmation dialog building blocks.
const dlgSection = (title, content) => {
  const sec = document.createElement("div");
  sec.append(textEl("div", "dlg-sec-title", title), content);
  dlgBody.appendChild(sec);
};
const dlgList = (className, items) => {
  const ul = document.createElement("ul");
  if (className) ul.className = className;
  for (const item of items) ul.appendChild(typeof item === "string" ? textEl("li", "", item) : item);
  return ul;
};
const dlgImpact = content => {
  if (typeof content === "string") return textEl("div", "dlg-impact", content);
  const box = document.createElement("div");
  box.className = "dlg-impact";
  box.appendChild(content);
  return box;
};
const dlgCommands = lines => textEl("pre", "dlg-cmds", lines.join("\n"));
const openConfirm = (kind, targets, fill) => {
  if (isLocked() || !targets.length || !confirmDlg || !dlgBody) return;
  const items = targets.map(item => item.key || item.name);
  const fingerprints = Object.fromEntries(targets.map((item, i) => [items[i], item.plan_fingerprint]));
  pendingManualCmd = "";
  pendingConfirm = {kind, items, fingerprints};
  if (dlgTitle) dlgTitle.textContent = t("confirm_title");
  if (dlgCancel) dlgCancel.textContent = t("confirm_cancel");
  if (dlgOk) dlgOk.textContent = t("confirm_run");
  dlgBody.innerHTML = "";
  fill();
  confirmDlg.showModal();
};
const copyText = text => {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text).catch(() => copyTextFallback(text));
  }
  return Promise.resolve(copyTextFallback(text));
};
const copyTextFallback = text => {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand("copy"); } catch (e) {}
  ta.remove();
};
const openManualPrompt = command => {
  if (!command || !confirmDlg || !dlgBody) return;
  pendingConfirm = null;
  pendingManualCmd = command;
  if (dlgTitle) dlgTitle.textContent = t("manual_update_title");
  if (dlgCancel) dlgCancel.textContent = t("manual_update_close");
  if (dlgOk) dlgOk.textContent = t("manual_update_copy");
  dlgBody.innerHTML = "";
  dlgBody.appendChild(dlgImpact(t("manual_update_desc")));
  const cmdBox = dlgCommands([command]);
  cmdBox.style.cursor = "pointer";
  cmdBox.onclick = () => {
    const sel = window.getSelection();
    if (!sel) return;
    const range = document.createRange();
    range.selectNodeContents(cmdBox);
    sel.removeAllRanges();
    sel.addRange(range);
  };
  dlgSection(t("manual_update_command"), cmdBox);
  confirmDlg.showModal();
};

const pluginTargetItem = p => {
  const verText = p.latest_version && p.latest_version !== p.version
    ? p.version + " → " + p.latest_version
    : p.version;
  const scopeText = p.scope ? " · " + t("plugins_scope", {scope: p.scope}) : "";
  const li = textEl("li", "", (AGENT_NAMES[p.agent] || p.agent) + " · " + p.name + " (" + verText + scopeText + ")");
  if (p.repo_url) {
    const link = textEl("a", "", "[" + t("plugins_changelog") + "]");
    link.href = p.repo_url + "/releases";
    link.target = "_blank";
    link.rel = "noopener";
    li.append(" ", link);
  }
  return li;
};
const pluginImpacts = targets => {
  const impacts = [];
  const majorNames = targets.filter(p => p.version_jump === "major").map(p => p.name);
  if (majorNames.length) impacts.push(t("confirm_impact_major", {names: majorNames.join(", ")}));
  const seenMp = new Set();
  for (const p of targets) {
    const mpKey = p.agent + ":" + p.marketplace;
    if (!p.needs_marketplace_refresh || !p.marketplace || seenMp.has(mpKey)) continue;
    seenMp.add(mpKey);
    if (p.agent === "codex") {
      const affected = (p.marketplace_affected && p.marketplace_affected.length) ? p.marketplace_affected.join(", ") : p.name;
      impacts.push(t("confirm_impact_codex_mp", {mp: p.marketplace, plugins: affected}));
    } else if (p.agent === "claude") {
      impacts.push(t("confirm_impact_claude_mp", {mp: p.marketplace}));
    }
  }
  if (targets.some(p => p.agent === "claude")) impacts.push(t("confirm_impact_claude_scope"));
  if (targets.some(p => p.agent === "codex" && p.update_strategy === "codex_local_add")) impacts.push(t("confirm_impact_codex_local"));
  if (targets.some(p => p.agent === "agy")) impacts.push(t("confirm_impact_agy_github"));
  return impacts;
};
// The exact steps the server runs: each plugin's own `commands`, built once in
// plugins.py. An identical step (a shared marketplace refresh) is listed once, as the
// server runs it once per batch. command_preview covers data saved by older versions.
const pluginCommandLines = targets => [...new Set(targets.flatMap(p =>
  p.command_lines || (p.command_preview || "").split(" && ").filter(Boolean)))];

const openPluginConfirm = keys => {
  const targets = keys.map(k => pluginMap.get(k)).filter(p => p && p.updatable);
  openConfirm("plugin", targets, () => {
    dlgSection(t("confirm_targets", {count: targets.length}), dlgList("dlg-list", targets.map(pluginTargetItem)));
    const impacts = pluginImpacts(targets);
    if (impacts.length) dlgSection(t("confirm_impact"), dlgImpact(dlgList("", impacts)));
    dlgSection(t("confirm_commands"), dlgCommands(pluginCommandLines(targets)));
  });
};

const skillTargetText = s => {
  const version = s.version && s.latest_version && s.version !== s.latest_version
    ? s.version + " → " + s.latest_version : s.version;
  const duplicate = [...skillMap.values()].some(other => other !== s && other.name === s.name);
  return s.name + (version ? " (" + version + ")" : "") + (duplicate ? " · " + s.path : "");
};

const openSkillConfirm = keys => {
  const targets = keys.map(k => skillMap.get(k)).filter(s => s && s.updatable);
  openConfirm("skill", targets, () => {
    dlgSection(t("confirm_targets", {count: targets.length}), dlgList("dlg-list", targets.map(skillTargetText)));
    if (targets.some(s => ["shared", "shared_all", "mixed"].includes(s.install_mode))) {
      dlgSection(t("confirm_impact"), dlgImpact(t("confirm_impact_skill_shared")));
    }
    dlgSection(t("confirm_commands"), dlgCommands(targets.map(s => s.command_preview).filter(Boolean)));
  });
};

const waitForReportServers = async expected => {
  const pending = new Map(Object.entries(expected));
  const ready = new Set();
  const deadline = Date.now() + 10000;
  while (pending.size && Date.now() < deadline) {
    try {
      const current = await fetch("/report-servers", {signal: AbortSignal.timeout(1000)})
        .then(ok).then(r => r.json());
      for (const [name, token] of pending) {
        if (current[name] !== token) continue;
        pending.delete(name);
        ready.add(name);
      }
    } catch (e) {
      // The checker can be offline until its successor binds the port.
    }
    if (pending.size) await new Promise(resolve => setTimeout(resolve, 500));
  }
  return ready;
};

// Runs one confirmed plugin or skill batch, showing the server's progress line meanwhile.
const runInventoryUpdate = async ({kind, items, fingerprints}) => {
  const inv = INVENTORY[kind];
  inventoryUpdating = true;
  inv.results = new Map();
  inv.summary = {running: true, seconds: null, line: ""};
  renderResultsBanner(kind);
  syncButtons();
  const start = Date.now();
  let line = "";
  const poll = async () => {
    try {
      const progress = await fetch("/progress").then(ok).then(r => r.json());
      if (progress.tool === inv.progressTag) line = progress.line || "";
    } catch (e) {}
    if (tick === null) return;
    inv.summary = {running: true, seconds: Math.round((Date.now() - start) / 1000), line};
    renderResultsBanner(kind);
    tick = setTimeout(poll, 500);
  };
  let tick = setTimeout(poll, 0);
  try {
    const res = await post(inv.updatePath, {keys: items, fingerprints});
    clearTimeout(tick);
    tick = null;
    const results = res.results || [];
    const restarting = res.restarting_reports || {};
    for (const item of results) inv.results.set(inv.idOf(item), item);
    inv.summary = {
      running: false, ok: Boolean(res.ok), total: res.selected_count ?? items.length, error: res.error,
      reportError: res.report_error,
      okCount: results.filter(r => r.ok).length,
      changed: results.filter(r => r.ok && r.changed).length,
      restarting: Object.keys(restarting).length > 0,
      invalidatedReports: (res.invalidated_reports || []).filter(name => !restarting[name]),
    };
    showInventory(kind, res);
    if (inv.summary.restarting) {
      inv.decorate();
      const ready = await waitForReportServers(restarting);
      inv.summary.restarting = false;
      inv.summary.invalidatedReports = res.invalidated_reports.filter(name => !ready.has(name));
      if (ready.has("ai-cli-version")) {
        try {
          sessionStorage.setItem(UPDATE_SUMMARY_KEY, JSON.stringify({
            token: restarting["ai-cli-version"], kind, summary: inv.summary,
          }));
        } catch (e) {}
      }
    }
  } catch (e) {
    inv.summary = {running: false, ok: false, okCount: 0, total: items.length, changed: 0,
      error: String(e), invalidatedReports: []};
  } finally {
    clearTimeout(tick);
    tick = null;
    inventoryUpdating = false;
    inv.decorate();
  }
};

if (dlgCancel) dlgCancel.onclick = () => { pendingConfirm = null; pendingManualCmd = ""; confirmDlg.close(); };
if (dlgOk) dlgOk.onclick = () => {
  if (pendingManualCmd) {
    void copyText(pendingManualCmd).then(() => {
      if (dlgOk) dlgOk.textContent = t("manual_update_copied");
    });
    return;
  }
  const job = pendingConfirm;
  pendingConfirm = null;
  confirmDlg.close();
  if (job && job.items.length) void runInventoryUpdate(job);
};

// Puts the summary above the table and the notes below it from a freshly saved page.
const swapSummary = (doc, fresh) => {
  for (const sel of ["#panel-cli .summary", "#foot"]) {
    const old = doc.querySelector(sel), now = fresh.querySelector(sel);
    if (old && now) old.replaceWith(doc.importNode(now, true));
  }
};
// Puts one re-checked row, and the summary above the table, in place without reloading.
const swapRow = (tool, html) => {
  const doc = document, fresh = new DOMParser().parseFromString(html, "text/html");
  const pick = d => d.querySelector('tr[data-row="' + CSS.escape(tool) + '"]');
  const oldRow = pick(doc), newRow = pick(fresh);
  if (!oldRow || !newRow) return null;
  const row = doc.importNode(newRow, true);
  oldRow.replaceWith(row);
  swapSummary(doc, fresh);
  decorate(doc);
  return row;
};
// Replaces the CLI panel after a failure, so old versions never look current.
const notice = text => '<div id="panel-cli"><p class="note">' + text.replace(/&/g, "&amp;").replace(/</g, "&lt;") + '</p></div>';
const ok = r => r.ok ? r : Promise.reject(r.status + " " + r.statusText);
const get = path => fetch(path + "?" + Date.now()).then(ok).then(r => r.text());
const post = (path, body) => fetch(path, {method: "POST", body: JSON.stringify(body || {}),
  headers: {"X-AI-CLI-Version": "1", "Content-Type": "application/json"}}).then(ok).then(r => r.json());
// One request per tool, none waiting for another: each row is swapped in as soon as its
// tool answers. A failed request says so on its row; once all have answered, the merged
// report is saved and its summary shown.
const check = (doc, tools) => {
  const lines = [];
  return Promise.all(tools.map(tool => post("/row", {tool}).then(r => {
    lines.push(...r.lines);
    const holder = doc.createElement("tbody");
    holder.innerHTML = r.html;
    doc.querySelector('tr[data-row="' + CSS.escape(tool) + '"]')?.replaceWith(holder.firstElementChild);
    decorate(doc);
  }, e => {
    lines.push(tool + "\tcheck failed (" + e + ")");
    const cell = doc.querySelector('tr[data-row="' + CSS.escape(tool) + '"] .skel')?.parentElement;
    if (cell) {
      cell.className = "bad";
      cell.textContent = t("check_error", {error: e});
    }
  }))).then(() => post("/finish", {lines})).then(r => {
    swapSummary(doc, new DOMParser().parseFromString(r.page, "text/html"));
    decorate(doc);
    stamp(Number(r.written));
  });
};
const pluginsSkeletonHtml = () => {
  const row = i => '<tr style="--i:' + i + '"><td><div class="skel md"></div><div class="skel sm"></div></td>' +
    '<td><div class="skel sm"></div></td><td><div class="skel sm"></div></td>' +
    '<td><div class="skel lg"></div></td>' +
    '<td><div class="skel pill-skel"></div></td></tr>';
  const groups = PLUGIN_AGENTS.map((a, gi) =>
    '<div class="plugin-group" data-agent="' + a + '">' +
    '<div class="plugin-group-head"><div class="plugin-group-title">' + (AGENT_NAMES[a] || a) + '</div>' +
    '<div class="plugin-group-meta"><div class="skel md" style="width:120px"></div></div></div>' +
    '<div class="plugin-table-wrap"><table><tbody aria-busy="true">' + [0, 1, 2].map(i => row(gi * 3 + i)).join("") + '</tbody></table></div></div>'
  ).join("");
  return '<p class="summary muted">' + t("plugins_checking") + '</p><div class="plugin-groups">' + groups + '</div>';
};
const skillsSkeletonHtml = () => {
  const row = i => '<tr style="--i:' + i + '"><td><div class="skel md"></div></td><td><div class="skel pill-skel"></div></td>' +
    '<td><div class="skel lg"></div></td><td><div class="skel pill-skel"></div></td>' +
    '<td><div class="skel pill-skel"></div></td></tr>';
  return '<p class="summary muted">' + t("skills_checking") + '</p>' +
    '<div class="tablewrap"><table><thead><tr>' +
    '<th>' + t("skills_col_skill") + '</th><th>' + t("skills_col_agents") + '</th>' +
    '<th>' + t("skills_col_source") + '</th><th>' + t("skills_col_upstream") + '</th>' +
    '<th>' + t("skills_col_status") + '</th></tr></thead><tbody aria-busy="true">' +
    [0, 1, 2, 3, 4, 5, 6].map(row).join("") + '</tbody></table></div>';
};
const pluginSlot = agent => panelPlugins?.querySelector('.plugin-group[data-agent="' + CSS.escape(agent) + '"]');
const refreshPlugins = () => runRefresh("plugins", () => {
  if (panelPlugins) panelPlugins.innerHTML = pluginsSkeletonHtml();
  // One request per agent; each fills its own group as it answers. Answers can arrive
  // in any order, so the full panel comes from the one the server saved last.
  let newest = null;
  const failedCards = new Map();
  const fail = (agent, error) => {
    const slot = pluginSlot(agent);
    const body = slot?.querySelector(".plugin-table-wrap");
    if (body) {
      const note = textEl("div", "note", t("plugins_error", {error: String(error)}));
      note.style.cssText = "margin:12px;box-shadow:none";
      body.replaceChildren(note);
    }
    if (slot) slot.dataset.refreshError = "";
    failedCards.set(agent, slot);
  };
  return Promise.all(PLUGIN_AGENTS.map(agent => post("/plugins/refresh", {agent}).then(r => {
    if (r.revision < INVENTORY.plugin.revision) return;
    if (!newest || r.revision > newest.revision) newest = r;
    if (r.error) {
      fail(agent, r.error);
      return;
    }
    const slot = pluginSlot(agent);
    if (slot) {
      const tmp = document.createElement("div");
      tmp.innerHTML = r.group_html || "";
      if (tmp.firstElementChild) slot.replaceWith(tmp.firstElementChild);
      else slot.remove();
    }
    if (r.group?.error) fail(agent, r.group.error);
  }, e => fail(agent, e)))).then(() => {
    if (newest && showInventory("plugin", newest)) {
      for (const [agent, card] of failedCards) {
        if (!card) continue;
        const slot = pluginSlot(agent);
        if (slot) slot.replaceWith(card);
        else panelPlugins?.querySelector(".plugin-groups")?.appendChild(card);
      }
    }
    forgetResults("plugin");
    decoratePlugins();
    return failedCards.size === 0;
  });
}, e => {
  if (panelPlugins) panelPlugins.replaceChildren(textEl("p", "summary bad", t("plugins_error", {error: String(e)})));
});
const refreshSkills = () => runRefresh("skills", () => {
  if (panelSkills) panelSkills.innerHTML = skillsSkeletonHtml();
  return post("/skills/refresh", {}).then(r => {
    if (r.revision < INVENTORY.skill.revision) return;
    if (r.error) throw new Error(r.error);
    showInventory("skill", r);
    forgetResults("skill");
    decorateSkills();
  });
}, e => {
  if (panelSkills) panelSkills.replaceChildren(textEl("p", "summary bad", t("check_error", {error: String(e)})));
});
// Runs after this script, so refresh() below is defined; with no report on disk yet it
// checks every tool at once.
Promise.resolve().then(() => {
  try {
    const lastUpdate = JSON.parse(sessionStorage.getItem(UPDATE_SUMMARY_KEY));
    sessionStorage.removeItem(UPDATE_SUMMARY_KEY);
    if (lastUpdate?.token === reportServerToken && INVENTORY[lastUpdate.kind]) {
      INVENTORY[lastUpdate.kind].summary = lastUpdate.summary;
    }
  } catch (e) {}
  setTab(activeTab);
  decorate(document);
  decoratePlugins();
  decorateSkills();
  const needPlugins = !pluginMap.size && panelPlugins && panelPlugins.querySelector(".skel");
  const needSkills = panelSkills && panelSkills.querySelector(".skel");
  const cliPromise = document.documentElement.dataset.empty ? refreshCli().then(() => document) : Promise.resolve(document);
  if (needPlugins) void refreshPlugins();
  if (needSkills) void refreshSkills();
  return cliPromise;
})
  .then(doc => {
    // A row whose check ran out of the chat report's 20 s is checked again here, with
    // the page's longer budget.
    const late = [...doc.querySelectorAll("tr[data-timeout]")];
    if (!late.length) return;
    for (const row of late) {
      row.removeAttribute("data-timeout");
      while (row.children.length > 1) row.lastElementChild.remove();
      row.insertAdjacentHTML("beforeend", SKELETON);
    }
    void runRefresh("cli", () => {
      stamp(0);
      return check(doc, late.map(row => row.dataset.row));
    }, e => showCli(notice(t("check_retry", {error: e}))));
  });
// Update or Update all starts the queue; the server also serializes other tabs' requests.
const enqueueTools = tools => {
  if (isLocked()) return;  // nothing joins a queue that is already running
  for (const tool of tools) {
    if (pending.has(tool)) continue;
    pending.add(tool);
    queue.push(tool);
  }
  syncButtons();
  if (!updating && queue.length) void updateTools();
};
// Drops queued tools that have not started (all of them by default); the running one
// carries on.
const cancelQueued = (tools = [...queue]) => {
  for (const tool of tools) {
    const at = queue.indexOf(tool);
    if (at < 0) continue;
    queue.splice(at, 1);
    pending.delete(tool);
  }
  syncButtons();
};
allButton.onclick = () => {
  if (activeTab === "plugins") {
    const keys = outdatedPluginKeys();
    if (keys.length) openPluginConfirm(keys);
    return;
  }
  if (activeTab === "skills") {
    const keys = outdatedSkillKeys();
    if (keys.length) openSkillConfirm(keys);
    return;
  }
  if (updating) cancelQueued();
  else enqueueTools([...document.querySelectorAll("tr[data-tool]")]
    .map(row => row.dataset.tool));
};
const updateTools = async () => {
  updating = true;
  syncButtons();
  let reloadAll = false;
  while (queue.length) {
    const tool = queue.shift();
    current = tool;
    syncButtons();  // the running row's button off, the queue count without it
    const doc = document;
    const row = doc.querySelector('tr[data-tool="' + CSS.escape(tool) + '"]');
    if (!row) {
      pending.delete(tool);
      current = "";
      syncButtons();
      continue;
    }
    const cell = row.lastElementChild, up = row.querySelector("button.acv-up");
    cell.querySelector(".acv-err")?.remove();
    const status = doc.createElement("div");
    status.className = "acv-run";
    status.textContent = t("updating");
    cell.appendChild(status);
    if (up) up.textContent = t("updating");
    const start = Date.now();
    let line = "";
    const tick = setInterval(() => {
      fetch("/progress").then(r => r.json()).then(p => {
        line = p.tool === tool ? p.line || "" : "";
      }).catch(() => {});
      status.textContent = Math.round((Date.now() - start) / 1000) + "s" + (line ? " · " + line : "");
      status.title = line;
    }, 500);
    let result;
    try {
      const r = await fetch("/update?tool=" + encodeURIComponent(tool),
                            {method: "POST", headers: {"X-AI-CLI-Version": "1"}});
      result = await r.json().catch(() => ({ok: false, error: r.status + " " + r.statusText}));
    } catch (e) {
      result = {ok: false, error: String(e)};
    }
    clearInterval(tick);
    if (result.ok) delete failures[tool];
    else {
      failures[tool] = result.error || "unknown error";
      if (result.manual_command) openManualPrompt(result.manual_command);
    }
    pending.delete(tool);
    current = "";
    const swapped = result.page ? swapRow(tool, result.page) : null;
    if (result.written) stamp(Number(result.written));
    if (swapped && !failures[tool]) {
      const note = doc.createElement("div");
      note.className = "acv-run";
      note.textContent = t("updated_just_now");
      swapped.lastElementChild.appendChild(note);
    } else if (!swapped) {
      reloadAll = true;  // no saved lines: fall back to a full check
      status.textContent = failures[tool] ? t("failed") + failures[tool] : t("done");
      status.title = status.textContent;
      if (up) up.textContent = failures[tool] ? t("retry") : t("updated_message");
    }
    syncButtons();
  }
  updating = false;
  decorate(document);
  if (reloadAll) await refreshCli(true);
  else syncButtons();
};
const refreshCli = (keepFailures = false) => runRefresh("cli", () => {
  if (!keepFailures) for (const k of Object.keys(failures)) delete failures[k];
  stamp(0);
  return get("/skeleton").then(showCli)
    .then(doc => check(doc, [...doc.querySelectorAll("tr[data-row]")].map(row => row.dataset.row)));
}, e => showCli(notice(t("check_retry", {error: e}))));
button.onclick = () => activeTab === "plugins" ? refreshPlugins() : activeTab === "skills" ? refreshSkills() : refreshCli();
watchReportServer(() => !isLocked());
