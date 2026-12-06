// Text Analyzer frontend: hash routes, no framework, no build step.
// Auth rides on the httpOnly cookie the API sets, so JS never touches the token.

const MIN = 150, MAX = 250, COUNT = 10;
const DRAFT_KEY = "draft-texts";
const view = document.getElementById("view");
let me = null;

// Same rule as app/text.py: words are runs of non-whitespace.
const countWords = (s) => (s.trim() ? s.trim().split(/\s+/).length : 0);

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  if (res.status === 204) return null;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(errorText(res.status, body));
    err.status = res.status;
    throw err;
  }
  return body;
}

function errorText(status, body) {
  const d = body.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) return d.map((e) => e.msg.replace(/^Value error, /, "")).join(". ");
  return status >= 500 ? "Something went wrong on our side. Please try again." : `Request failed (${status}).`;
}

const fmtDate = (iso) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

function render(templateId) {
  view.replaceChildren(document.getElementById(templateId).content.cloneNode(true));
}

function setNav(active) {
  document.getElementById("nav").hidden = !me;
  document.getElementById("who").textContent = me ? me.email : "";
  document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === active));
}

// ---------- routes ----------

async function route() {
  const hash = location.hash || "#/new";
  if (!me) {
    try { me = await api("/auth/me"); } catch { me = null; }
  }
  if (!me) { setNav(null); return showAuth(); }
  const detail = hash.match(/^#\/s\/(\d+)$/);
  if (detail) { setNav("history"); return showDetail(detail[1]); }
  if (hash === "#/history") { setNav("history"); return showHistory(); }
  setNav("new");
  showNew();
}

function showAuth() {
  render("tpl-auth");
  const form = document.getElementById("auth-form");
  const error = document.getElementById("auth-error");
  const submit = form.querySelector("button[type=submit]");
  let mode = "login";

  view.querySelectorAll("[data-mode]").forEach((tab) =>
    tab.addEventListener("click", () => {
      mode = tab.dataset.mode;
      view.querySelectorAll("[data-mode]").forEach((t) => t.setAttribute("aria-selected", t === tab));
      submit.textContent = mode === "login" ? "Log in" : "Create account";
      form.password.autocomplete = mode === "login" ? "current-password" : "new-password";
      document.getElementById("pw-hint").hidden = mode === "login";
      error.hidden = true;
    })
  );

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    error.hidden = true;
    const email = form.email.value.trim();
    const password = form.password.value;
    const problem =
      !/^\S+@\S+\.\S+$/.test(email) ? "Enter a valid email address." :
      password.length < 8 ? "Password must be at least 8 characters." : null;
    if (problem) { error.textContent = problem; error.hidden = false; return; }

    submit.disabled = true;
    try {
      const res = await api(`/auth/${mode}`, { method: "POST", body: JSON.stringify({ email, password }) });
      me = res.user;
      location.hash = "#/new";
      route();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
    } finally {
      submit.disabled = false;
    }
  });
}

function showNew() {
  render("tpl-new");
  const boxes = document.getElementById("boxes");
  const analyze = document.getElementById("analyze");
  const readyCount = document.getElementById("ready-count");
  const error = document.getElementById("submit-error");
  const draft = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "[]");

  const areas = Array.from({ length: COUNT }, (_, i) => {
    const box = document.createElement("div");
    box.className = "box";
    box.innerHTML = `<div class="box-head"><strong></strong><span class="counter"></span></div><textarea></textarea>`;
    box.querySelector("strong").textContent = `Text ${i + 1}`;
    const area = box.querySelector("textarea");
    area.setAttribute("aria-label", `Text ${i + 1}`);
    area.value = draft[i] || "";
    area.addEventListener("input", update);
    boxes.append(box);
    return area;
  });

  function update() {
    let ready = 0;
    for (const area of areas) {
      const n = countWords(area.value);
      const state = n === 0 ? "empty" : n < MIN ? "short" : n > MAX ? "long" : "ok";
      if (state === "ok") ready++;
      const box = area.closest(".box");
      box.dataset.state = state;
      box.querySelector(".counter").textContent =
        state === "short" ? `${n} words · ${MIN - n} more needed` :
        state === "long" ? `${n} words · ${n - MAX} too many` :
        state === "ok" ? `${n} words ✓` : `0 / ${MIN}–${MAX} words`;
    }
    readyCount.textContent = `${ready} of ${COUNT} ready`;
    analyze.disabled = ready !== COUNT;
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify(areas.map((a) => a.value)));
  }

  document.getElementById("fill").addEventListener("click", async () => {
    const samples = await fetch("/static/samples.json").then((r) => r.json());
    areas.forEach((a, i) => (a.value = samples[i]));
    update();
  });
  document.getElementById("clear").addEventListener("click", () => {
    areas.forEach((a) => (a.value = ""));
    error.hidden = true;
    update();
  });

  document.getElementById("texts-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    error.hidden = true;
    analyze.disabled = true;
    analyze.innerHTML = '<span class="spinner"></span>Analyzing…';
    areas.forEach((a) => (a.readOnly = true));
    try {
      const sub = await api("/submissions", {
        method: "POST",
        body: JSON.stringify({ texts: areas.map((a) => a.value) }),
      });
      sessionStorage.removeItem(DRAFT_KEY);
      location.hash = `#/s/${sub.id}`;
    } catch (err) {
      if (err.status === 401) return logoutLocal();
      error.textContent = err.message;
      error.hidden = false;
      analyze.textContent = "Try again";
      areas.forEach((a) => (a.readOnly = false));
      analyze.disabled = false;
    }
  });

  update();
}

async function showHistory() {
  render("tpl-history");
  const list = document.getElementById("history-list");
  const more = document.getElementById("history-more");
  list.innerHTML = '<li class="skeleton"></li><li class="skeleton"></li><li class="skeleton"></li>';
  let offset = 0;

  async function load() {
    try {
      const page = await api(`/submissions?limit=20&offset=${offset}`);
      if (offset === 0) list.replaceChildren();
      if (page.total === 0) {
        list.innerHTML = `<li class="card empty"><h2>No analyses yet</h2>
          <p class="muted">Your past submissions will show up here.</p>
          <a class="primary button-link" href="#/new">Start one</a></li>`;
      }
      for (const s of page.items) list.append(historyRow(s));
      offset += page.items.length;
      more.replaceChildren();
      if (offset < page.total) {
        const btn = document.createElement("button");
        btn.className = "ghost";
        btn.textContent = "Load more";
        btn.onclick = () => { btn.disabled = true; load(); };
        more.append(btn);
      }
    } catch (err) {
      if (err.status === 401) return logoutLocal();
      list.replaceChildren(errorCard(err.message, load));
    }
  }
  load();
}

function historyRow(s) {
  const li = document.createElement("li");
  li.innerHTML = `<a><div class="card"><p class="eyebrow"></p><p class="preview"></p></div></a>`;
  li.querySelector("a").href = `#/s/${s.id}`;
  li.querySelector(".eyebrow").textContent = `#${s.id} · ${fmtDate(s.created_at)}`;
  li.querySelector(".preview").textContent = s.analysis.analysis_text;
  return li;
}

async function showDetail(id) {
  render("tpl-detail");
  const analysis = document.getElementById("d-analysis");
  analysis.innerHTML = '<span class="skeleton" style="display:block"></span>';
  try {
    const s = await api(`/submissions/${id}`);
    document.getElementById("d-meta").textContent = `Analysis #${s.id} · ${fmtDate(s.created_at)}`;
    analysis.textContent = s.analysis.analysis_text;
    document.getElementById("d-count").textContent =
      `${s.analysis.word_count} / 100 words · ${s.analysis.model_used}` +
      (s.analysis.from_cache ? " · reused from an identical earlier submission" : "");
    const items = document.getElementById("d-items");
    for (const item of s.items) {
      const d = document.createElement("details");
      d.innerHTML = "<summary><strong></strong><span></span></summary><p></p>";
      d.querySelector("strong").textContent = `Text ${item.position} · ${item.word_count} words`;
      d.querySelector("span").textContent = item.content.slice(0, 80) + "…";
      d.querySelector("p").textContent = item.content;
      items.append(d);
    }
  } catch (err) {
    if (err.status === 401) return logoutLocal();
    view.replaceChildren(errorCard(err.status === 404 ? "That submission doesn't exist." : err.message));
  }
}

function errorCard(message, retry) {
  const card = document.createElement("div");
  card.className = "card empty";
  card.innerHTML = '<p class="error"></p>';
  card.querySelector("p").textContent = message;
  if (retry) {
    const btn = document.createElement("button");
    btn.className = "ghost";
    btn.textContent = "Retry";
    btn.onclick = retry;
    card.append(btn);
  }
  return card;
}

// Session expired or logged out. The draft is kept so a 401 never loses typed work.
function logoutLocal() {
  me = null;
  location.hash = "#/login";
  route();
}

document.getElementById("logout").addEventListener("click", async () => {
  await api("/auth/logout", { method: "POST" }).catch(() => {});
  sessionStorage.removeItem(DRAFT_KEY);
  logoutLocal();
});
window.addEventListener("hashchange", route);
route();
