// Text Analyzer frontend: hash routes, no framework, no build step.
// Auth rides on the httpOnly cookie the API sets, so JS never touches the token.

const MIN = 150, MAX = 250, COUNT = 10, BUDGET = 100;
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
  if (Array.isArray(d) && d.length) {
    const msg = d.map((e) => e.msg.replace(/^Value error, /, "")).join(". ");
    return msg.charAt(0).toUpperCase() + msg.slice(1) + ".";
  }
  return status >= 500 ? "The server hit an error. Try again in a moment." : `Request failed (${status}).`;
}

const fmtDate = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const fmtTime = (iso) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

// Builds an element from an HTML skeleton; text is always set with textContent.
function el(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

function render(templateId) {
  view.replaceChildren(document.getElementById(templateId).content.cloneNode(true));
}

function setNav(active) {
  document.getElementById("nav").hidden = !me;
  document.getElementById("who").textContent = me ? me.email : "";
  document.querySelectorAll("[data-nav]").forEach((a) => {
    a.classList.toggle("active", a.dataset.nav === active);
    if (a.dataset.nav === active) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
}

function wordState(n) {
  return n === 0 ? "empty" : n < MIN ? "short" : n > MAX ? "long" : "ok";
}

function meter(percent) {
  const m = el('<span class="meter" aria-hidden="true"><i></i></span>');
  m.firstChild.style.setProperty("--fill", `${percent}%`);
  return m;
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
      !/^\S+@\S+\.\S+$/.test(email) ? "Enter an email address like name@example.com." :
      password.length < 8 ? "Use a password of at least 8 characters." : null;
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
  const strip = document.getElementById("strip");
  const analyze = document.getElementById("analyze");
  const readyCount = document.getElementById("ready-count");
  const error = document.getElementById("submit-error");
  const draft = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "[]");

  const slots = Array.from({ length: COUNT }, (_, i) => {
    const n = i + 1;
    const slot = el(`<section class="slot" id="slot-${n}">
        <div class="slot-num" aria-hidden="true"></div>
        <div><textarea></textarea><div class="slot-meta"></div></div>
      </section>`);
    slot.querySelector(".slot-num").textContent = n;
    const area = slot.querySelector("textarea");
    area.setAttribute("aria-label", `Text ${n} of ${COUNT}`);
    area.placeholder = n === 1 ? "Paste or type the first text here…" : `Text ${n}`;
    area.value = draft[i] || "";
    area.addEventListener("input", update);
    boxes.append(slot);

    const item = el('<li><button type="button"><span class="n"></span></button></li>');
    const button = item.querySelector("button");
    button.querySelector(".n").textContent = n;
    button.append(meter(0), el('<span class="c"></span>'));
    button.addEventListener("click", () => {
      slot.scrollIntoView({ behavior: "smooth", block: "start" });
      area.focus({ preventScroll: true });
    });
    strip.append(item);
    return { slot, area, button };
  });

  function update() {
    let ready = 0;
    for (const [i, { slot, area, button }] of slots.entries()) {
      const n = countWords(area.value);
      const state = wordState(n);
      if (state === "ok") ready++;
      slot.dataset.state = button.dataset.state = state;
      button.querySelector(".meter i").style.setProperty("--fill", `${Math.min(n, MAX) / MAX * 100}%`);
      button.querySelector(".c").textContent = n;
      button.setAttribute("aria-label", `Text ${i + 1}: ${n} words${state === "ok" ? ", ready" : ""}`);
      slot.querySelector(".slot-meta").textContent =
        state === "short" ? `${n} words, ${MIN - n} more needed` :
        state === "long" ? `${n} words, ${n - MAX} over the limit` :
        state === "ok" ? `${n} words` : `${MIN} to ${MAX} words`;
    }
    readyCount.textContent = ready === COUNT ? "All 10 texts are ready" : `${ready} of ${COUNT} ready`;
    analyze.disabled = ready !== COUNT;
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify(slots.map((s) => s.area.value)));
  }

  document.getElementById("fill").addEventListener("click", async () => {
    const samples = await fetch("/static/samples.json").then((r) => r.json());
    slots.forEach((s, i) => (s.area.value = samples[i]));
    update();
  });
  document.getElementById("clear").addEventListener("click", () => {
    if (slots.some((s) => s.area.value.trim()) && !confirm("Clear all ten texts?")) return;
    slots.forEach((s) => (s.area.value = ""));
    error.hidden = true;
    update();
  });

  document.getElementById("texts-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    error.hidden = true;
    analyze.disabled = true;
    analyze.innerHTML = '<span class="spinner" aria-hidden="true"></span>Reading 10 texts…';
    slots.forEach((s) => (s.area.readOnly = true));
    try {
      const sub = await api("/submissions", {
        method: "POST",
        body: JSON.stringify({ texts: slots.map((s) => s.area.value) }),
      });
      sessionStorage.removeItem(DRAFT_KEY);
      location.hash = `#/s/${sub.id}`;
    } catch (err) {
      if (err.status === 401) return logoutLocal();
      error.textContent = err.message;
      error.hidden = false;
      analyze.textContent = "Try again";
      slots.forEach((s) => (s.area.readOnly = false));
      analyze.disabled = false;
    }
  });

  update();
}

async function showHistory() {
  render("tpl-history");
  const list = document.getElementById("history-list");
  const more = document.getElementById("history-more");
  list.replaceChildren(...Array.from({ length: 3 }, () => el('<li class="skeleton" aria-hidden="true"></li>')));
  let offset = 0;

  async function load() {
    try {
      const page = await api(`/submissions?limit=20&offset=${offset}`);
      if (offset === 0) list.replaceChildren();
      if (page.total === 0) {
        list.replaceWith(el(`<div class="empty">
            <h2>No analyses yet</h2>
            <p class="muted">Each set of ten texts you analyze is kept here, so you can come back to it.</p>
            <a class="secondary" href="#/new">Start your first analysis</a>
          </div>`));
        return;
      }
      for (const s of page.items) list.append(historyRow(s));
      offset += page.items.length;
      more.replaceChildren();
      if (offset < page.total) {
        const btn = el('<button class="secondary" type="button">Show older analyses</button>');
        btn.onclick = () => { btn.disabled = true; load(); };
        more.append(btn);
      }
    } catch (err) {
      if (err.status === 401) return logoutLocal();
      list.replaceChildren(errorBlock(err.message, load));
    }
  }
  load();
}

function historyRow(s) {
  const li = el(`<li><a class="row">
      <div class="row-date"><div class="d"></div><div class="t"></div></div>
      <div><p class="row-text"></p><div class="row-budget"><span class="w"></span></div></div>
    </a></li>`);
  li.querySelector("a").href = `#/s/${s.id}`;
  li.querySelector(".d").textContent = fmtDate(s.created_at);
  li.querySelector(".t").textContent = fmtTime(s.created_at);
  li.querySelector(".row-text").textContent = s.analysis.analysis_text;
  li.querySelector(".row-budget").prepend(meter(s.analysis.word_count / BUDGET * 100));
  li.querySelector(".w").textContent = `${s.analysis.word_count} of ${BUDGET} words`;
  return li;
}

async function showDetail(id) {
  render("tpl-detail");
  const analysis = document.getElementById("d-analysis");
  analysis.replaceChildren(el('<span class="skeleton" style="display:block" aria-label="Loading"></span>'));
  try {
    const s = await api(`/submissions/${id}`);
    const a = s.analysis;
    document.getElementById("d-meta").textContent = `Analyzed on ${fmtDate(s.created_at)} at ${fmtTime(s.created_at)}`;
    analysis.textContent = a.analysis_text;

    // The word budget: 100 ticks, one per allowed word, filled for each word used.
    const budget = document.getElementById("d-budget");
    budget.setAttribute("aria-label", `${a.word_count} of ${BUDGET} words used`);
    for (let i = 0; i < BUDGET; i++) {
      const tick = document.createElement("i");
      if (i < a.word_count) { tick.className = "on"; tick.style.setProperty("--i", i); }
      budget.append(tick);
    }
    const label = document.getElementById("d-count");
    const strong = document.createElement("strong");
    strong.textContent = a.word_count;
    label.append(strong, ` of ${BUDGET} words, written by ${a.model_used}.`);
    if (a.from_cache) label.append(" Reused from an earlier submission of the same ten texts.");

    const copy = document.getElementById("d-copy");
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(a.analysis_text); copy.textContent = "Copied"; }
      catch { copy.textContent = "Copy failed; select the text instead"; }
    });

    const items = document.getElementById("d-items");
    for (const item of s.items) {
      const li = el(`<li><details><summary><span class="n"></span><span class="first"></span><span class="wc"></span></summary>
          <p class="full"></p></details></li>`);
      li.querySelector(".n").textContent = item.position;
      li.querySelector(".first").textContent = item.content;
      li.querySelector(".wc").textContent = `${item.word_count} words`;
      li.querySelector(".full").textContent = item.content;
      items.append(li);
    }
  } catch (err) {
    if (err.status === 401) return logoutLocal();
    view.replaceChildren(errorBlock(err.status === 404 ? "This analysis doesn't exist, or it belongs to another account." : err.message));
  }
}

function errorBlock(message, retry) {
  const box = el('<div class="empty"><p class="error"></p></div>');
  box.firstChild.textContent = message;
  if (retry) {
    const btn = el('<button class="secondary" type="button">Try again</button>');
    btn.onclick = retry;
    box.append(btn);
  } else {
    box.append(el('<a class="secondary" href="#/history">Go to history</a>'));
  }
  return box;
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
