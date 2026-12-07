const SKELETON = __SKELETON__;
const root = document.documentElement;
const button = document.getElementById("refresh");
const themePicker = document.getElementById("theme-picker"), themeBtn = document.getElementById("theme");
const themeLabel = themeBtn.querySelector(".sel-label"), themeMenu = document.getElementById("theme-menu");
const themeOpts = [...themeMenu.querySelectorAll(".sel-opt")];
let state = "refresh";
const word = key => reportT(key === "busy" ? "refreshing" : key);
const GLOBE = __GLOBE__;
const THEMES = ["auto", "light", "dark"];
let theme = "auto";  // Auto follows the OS; the choice is kept per browser
try { theme = localStorage.getItem("aiu-theme") || "auto"; } catch (e) {}
if (!THEMES.includes(theme)) theme = "auto";
const setThemeMenuOpen = open => {
  themeMenu.hidden = !open;
  themeBtn.setAttribute("aria-expanded", String(open));
};
const syncThemePicker = () => {
  themeLabel.textContent = word(theme);
  for (const opt of themeOpts) opt.setAttribute("aria-selected", String(opt.dataset.themeValue === theme));
};
// The report's own switch rewrites the language button as plain text, so its icon is put back here.
const relabel = () => {
  const lang = document.getElementById("lang");
  lang.innerHTML = GLOBE + "<span>" + reportT("language_target") + "</span>";
  themeBtn.setAttribute("aria-label", reportT("theme"));
  themeMenu.setAttribute("aria-label", reportT("theme"));
  button.querySelector("span").textContent = word(state);
  for (const opt of themeOpts) opt.querySelector("span").textContent = word(opt.dataset.themeValue);
  syncThemePicker();
  document.querySelectorAll('[data-provider-login]').forEach(signIn => {
    if (!signIn.disabled) signIn.textContent = reportT('sign_in', {name: signIn.dataset.providerName});
  });
};
window.addEventListener("reportlanguagechange", relabel);
const applyTheme = () => {
  if (theme === "auto") delete root.dataset.theme;
  else root.dataset.theme = theme;
};
applyTheme();
relabel();
themeBtn.onclick = () => setThemeMenuOpen(themeMenu.hidden);
for (const opt of themeOpts) {
  opt.onclick = () => {
    theme = THEMES.includes(opt.dataset.themeValue) ? opt.dataset.themeValue : "auto";
    try { localStorage.setItem("aiu-theme", theme); } catch (e) {}
    applyTheme();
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
const ok = r => r.ok ? r : Promise.reject(r.status + " " + r.statusText);
const get = path => fetch(path + "?" + Date.now()).then(ok).then(r => r.text());
const post = (path, body) => fetch(path, {method: "POST", body: JSON.stringify(body || {}),
  headers: {"X-AI-Usage": "1", "Content-Type": "application/json"}}).then(ok).then(r => r.json());
function bindProviderLogin(doc) {
  doc.querySelectorAll('[data-provider-login]').forEach(signIn => {
    const provider = signIn.dataset.providerLogin, name = signIn.dataset.providerName;
    const command = provider === 'CLAUDE' ? 'claude auth login' : 'codex login';
    signIn.hidden = false;
    signIn.onclick = async () => {
      const status = doc.getElementById(provider.toLowerCase() + '-login-status');
      signIn.disabled = true;
      signIn.textContent = reportT('signing_in');
      status.hidden = false;
      status.textContent = reportT('authorize', {name});
      try {
        const result = await post('/login', {id: provider});
        status.textContent = result.message;
        if (result.ok) button.click();
      } catch (error) {
        status.textContent = reportT('login_failed', {command});
      } finally {
        signIn.disabled = false;
        signIn.textContent = reportT('sign_in', {name});
      }
    };
  });
}
// Everything in <main> under the header.
const below = () => [...document.querySelector("main").children].filter(el => !el.matches(".top"));
// Puts a freshly fetched page's content under this header, keeping the header itself.
const swap = html => {
  const fresh = new DOMParser().parseFromString(html, "text/html").querySelector("main");
  fresh.querySelector(".top")?.remove();
  below().forEach(el => el.remove());
  document.querySelector("main").append(...fresh.children);
};
// Replaces the report after a failure, so old numbers never look current.
const notice = text => {
  below().forEach(el => el.remove());
  const note = document.createElement("p");
  note.className = "note";
  note.textContent = text;
  document.querySelector("main").append(note);
};
// One request per provider (and one for the benchmark), none waiting for another. A
// failed card says so in place; once all have answered the merged report is saved.
const update = (ids, bench) => {
  const sections = [];
  const jobs = ids.map(id => post("/card", {id}).then(r => {
    sections.push(r.raw);
    document.querySelector('.card[data-id="' + id + '"]').outerHTML = r.html;
    window.syncCardAccordions?.();
    window.updateResetExpiry?.();
    bindProviderLogin(document);
    bindCardRefresh();
  }, e => {
    sections.push("### " + id + "\nusage call failed (" + e + ")\n");
    const note = document.createElement("div");
    note.className = "note";
    note.textContent = reportT('fetch_failed', {error: e, action: word('refresh')});
    document.querySelector('.card[data-id="' + id + '"] .skel-body')?.replaceWith(note);
  }));
  if (bench) jobs.push(post("/bench").then(r => {
    sections.push(r.raw);
    document.getElementById("bench").innerHTML = r.html;
  }, e => {
    sections.push("### CURSORBENCH\nbench failed (" + e + ")\n");
    document.getElementById("bench").innerHTML = "";
  }));
  return Promise.all(jobs).then(() => post("/finish", {sections}));
};
const busy = work => {
  button.disabled = true;
  state = "busy";
  relabel();
  return work()
    .then(() => { state = "refresh"; })
    .catch(e => {
      notice(reportT('fetch_failed', {error: e, action: word('retry')}));
      state = "retry";
    })
    .finally(() => { button.disabled = false; relabel(); });
};
// Puts the skeleton in place of a card's figures while it is fetched again.
const loadingCard = card => {
  [...card.children].filter(el => !el.matches("header, .now")).forEach(el => el.remove());
  card.querySelector(".now").insertAdjacentHTML("beforebegin", SKELETON);
};
// Each card's own Refresh re-fetches only that provider; the others keep their figures.
function bindCardRefresh() {
  document.querySelectorAll(".card [data-card-refresh]").forEach(own => {
    own.hidden = false;
    own.onclick = () => {
      const card = own.closest(".card");
      own.disabled = true;
      loadingCard(card);
      update([card.dataset.id], false).finally(() => { own.disabled = false; });
    };
  });
}
bindProviderLogin(document);
bindCardRefresh();
watchReportServer(() => state !== "busy");
button.onclick = () => busy(() => get("/skeleton").then(html => {
  swap(html);
  window.syncCardAccordions?.();
  return update([...document.querySelectorAll(".card[data-id]")].map(card => card.dataset.id), true);
}));
if (root.dataset.empty) {
  button.click();  // no report on disk yet
} else {
  // A card whose lookup ran out of the chat report's 20 s is fetched again here,
  // with the page's longer budget.
  const late = [...document.querySelectorAll(".card[data-timeout]")];
  if (late.length) {
    late.forEach(loadingCard);
    busy(() => update(late.map(card => card.dataset.id), false));
  }
}
