/* Doubt Radar web app. Analytics data comes from data.js (admins only, loaded after login). */
let DATA = null;
let DOUBTS = [];
let ME = null;  // {id, username, role}
const $ = (s) => document.querySelector(s);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

// Turn compact arrays back into objects
const toDoubts = (DATA) => DATA.doubts.map((arr) => {
  const o = Object.fromEntries(DATA.fields.map((f, i) => [f, arr[i]]));
  o.mins = +o.first_response_minutes;
  o.hour = +o.created_at.slice(11, 13);
  o.night = o.hour >= 22 || o.hour < 6;
  o.ratingN = o.rating ? +o.rating : null;
  o.resolvedB = o.resolved === "true";
  return o;
});

const TYPE_COLORS = { "Concept": "#7c8aff", "Numerical": "#22d3ee", "Exam strategy": "#a78bfa", "Platform/Tech issue": "#ff7a45", "Content error": "#f472b6" };
const ROUTE_ICONS = { "AI tutor": "🤖", "Subject teacher": "👩‍🏫", "Mentor": "🧭", "Tech support": "🛠️", "Content team": "📝" };

// ---------- Helpers ----------
const median = (xs) => { if (!xs.length) return 0; const s = [...xs].sort((a, b) => a - b); const m = s.length >> 1; return Math.round(s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2); };
const avgRating = (rows) => { const r = rows.map((d) => d.ratingN).filter(Boolean); return r.length ? +(r.reduce((a, b) => a + b, 0) / r.length).toFixed(2) : 0; };
const pct = (n, d) => (d ? Math.round((100 * n) / d) : 0);
const groupBy = (rows, fn) => rows.reduce((g, r) => ((g[fn(r)] ||= []).push(r), g), {});
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function countUp(node, to, { decimals = 0, suffix = "", duration = 900 } = {}) {
  if (reduceMotion) { node.innerHTML = to.toFixed(decimals) + suffix; return; }
  const start = performance.now();
  const step = (t) => {
    const p = Math.min(1, (t - start) / duration);
    const eased = 1 - Math.pow(1 - p, 3);
    node.innerHTML = (to * eased).toFixed(decimals) + suffix;
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ---------- Theme ----------
function initTheme() {
  // initial theme is set by the inline script in index.html (before first paint)
  $("#theme-btn").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("dr-theme", next); } catch (e) { /* ignore */ }
    if (DATA) drawCharts();
  });
}

// ---------- Router ----------
const pages = ["ask", "overview", "doubts", "triage", "quality", "users"];
function route() {
  let page = pages.includes(location.hash.slice(1)) ? location.hash.slice(1) : "ask";
  if (page !== "ask" && (!ME || ME.role !== "admin" || (!DATA && page !== "users" && page !== "triage"))) page = "ask";
  document.querySelectorAll(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + page));
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
  if (page === "overview") renderOverview();
  if (page === "quality") renderQuality();
  if (page === "users") loadUsers();
  if (page === "ask") setTimeout(() => $("#ask-input").focus(), 50);
  window.scrollTo({ top: 0 });
}

// ---------- Overview ----------
let batch = "All";
let charts = [];

function filtered() { return batch === "All" ? DOUBTS : DOUBTS.filter((d) => d.batch === batch); }

function initBatchFilter() {
  const box = $("#batch-filter");
  ["All", ...new Set(DOUBTS.map((d) => d.batch))].forEach((b) => {
    const btn = el("button", b === batch ? "on" : "", b);
    btn.addEventListener("click", () => {
      batch = b;
      box.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === btn));
      renderOverview();
    });
    box.append(btn);
  });
}

function renderOverview() {
  const rows = filtered();
  const routes = groupBy(rows, (d) => d.route_to);
  const kpis = [
    { label: "Doubts", value: rows.length },
    { label: "Resolved", value: pct(rows.filter((d) => d.resolvedB).length, rows.length), suffix: "<small>%</small>" },
    { label: "Median first reply", value: median(rows.map((d) => d.mins)), suffix: "<small> min</small>" },
    { label: "Avg rating", value: avgRating(rows), decimals: 2, suffix: "<small> / 5</small>" },
    { label: "AI tutor can take", value: pct((routes["AI tutor"] || []).length, rows.length), suffix: "<small>%</small>", highlight: true },
  ];
  const box = $("#kpis");
  box.replaceChildren();
  kpis.forEach((k, i) => {
    const card = el("div", "card kpi" + (k.highlight ? " highlight" : ""));
    card.style.animationDelay = i * 60 + "ms";
    const v = el("div", "value");
    card.append(el("div", "label", k.label), v);
    box.append(card);
    countUp(v, k.value, { decimals: k.decimals || 0, suffix: k.suffix || "" });
  });
  $("#tag-source").textContent = DATA.source === "ai" ? "Tagged by " + DATA.model : "Sample labels";
  renderInsights(rows);
  drawCharts();
}

function renderInsights(rows) {
  const ol = $("#insights");
  ol.replaceChildren();
  if (rows.length < 20) return;
  const chapters = Object.entries(groupBy(rows.filter((d) => d.subject !== "Not academic"), (d) => d.chapter)).sort((a, b) => b[1].length - a[1].length);
  const night = rows.filter((d) => d.night), day = rows.filter((d) => !d.night);
  const langs = groupBy(rows, (d) => d.language);
  const fast = rows.filter((d) => d.mins < 30), slow = rows.filter((d) => d.mins >= 120);
  const types = Object.entries(groupBy(rows, (d) => d.doubt_type)).sort((a, b) => median(b[1].map((d) => d.mins)) - median(a[1].map((d) => d.mins)));
  const [topCh, topRows] = chapters[0];
  const [slowType, slowRows] = types[0];
  const items = [
    [`${topCh}`, ` is ${pct(topRows.length, rows.length)}% of all doubts. A revision video plus a solved-problem set here would cut the most volume.`],
    [`${median(night.map((d) => d.mins))} min`, ` is the median wait for night doubts (10pm–6am) vs ${median(day.map((d) => d.mins))} min in the day. ${pct(night.length, rows.length)}% of doubts arrive at night: an AI tutor for the night shift is the clearest win.`],
  ];
  if (langs.Hinglish && langs.English) {
    items.push([`Hinglish`, ` doubts are ${pct(langs.Hinglish.length, rows.length)}% of volume but wait longer (${median(langs.Hinglish.map((d) => d.mins))} vs ${median(langs.English.map((d) => d.mins))} min) and rate lower (${avgRating(langs.Hinglish)} vs ${avgRating(langs.English)}). The AI tutor must answer in Hinglish.`]);
  }
  items.push([`${avgRating(fast)} → ${avgRating(slow)}`, ` is how ratings drop from replies under 30 min to replies over 2 hours. Speed drives satisfaction.`]);
  items.push([`${slowType}`, ` reports are the slowest (median ${median(slowRows.map((d) => d.mins))} min) and only ${pct(slowRows.filter((d) => d.resolvedB).length, slowRows.length)}% get resolved. They need their own queue.`]);
  items.forEach(([bold, rest], i) => {
    const li = el("li");
    li.style.animationDelay = 200 + i * 80 + "ms";
    const span = el("span");
    span.append(el("b", null, bold), document.createTextNode(rest));
    li.append(span);
    ol.append(li);
  });
}

function drawCharts() {
  if (!window.Chart || !$("#page-overview").classList.contains("active")) return;
  charts.forEach((c) => c.destroy());
  const rows = filtered();
  const accent = css("--accent"), accent2 = css("--accent-2"), warn = css("--warn"), muted = css("--muted"), grid = css("--grid"), panel = css("--panel-solid");
  Chart.defaults.color = muted;
  Chart.defaults.font.family = "Inter, system-ui, sans-serif";
  Chart.defaults.animation = reduceMotion ? false : { duration: 900, easing: "easeOutQuart" };
  const tooltip = { backgroundColor: panel, titleColor: css("--text"), bodyColor: css("--text"), borderColor: css("--border-strong"), borderWidth: 1, padding: 10, cornerRadius: 8 };
  const axes = (horizontal) => ({
    x: { grid: { color: horizontal ? grid : "transparent" }, border: { display: false } },
    y: { grid: { color: horizontal ? "transparent" : grid }, border: { display: false }, beginAtZero: true },
  });
  const base = (horizontal) => ({ responsive: true, maintainAspectRatio: false, indexAxis: horizontal ? "y" : "x", plugins: { legend: { display: false }, tooltip }, scales: axes(horizontal) });

  const chapters = Object.entries(groupBy(rows.filter((d) => d.subject !== "Not academic"), (d) => d.chapter)).map(([k, v]) => [k, v.length]).sort((a, b) => b[1] - a[1]).slice(0, 8);
  const types = Object.entries(groupBy(rows, (d) => d.doubt_type)).map(([k, v]) => [k, median(v.map((d) => d.mins))]).sort((a, b) => b[1] - a[1]);
  const hours = Array.from({ length: 24 }, (_, h) => rows.filter((d) => d.hour === h).length);
  const routes = Object.entries(groupBy(rows, (d) => d.route_to)).map(([k, v]) => [k, v.length]).sort((a, b) => b[1] - a[1]);
  const routeColors = [accent, accent2, "#a78bfa", warn, "#f472b6"];

  charts = [
    new Chart($("#c-chapters"), { type: "bar", options: base(true), data: { labels: chapters.map((c) => c[0]), datasets: [{ data: chapters.map((c) => c[1]), backgroundColor: chapters.map((_, i) => (i === 0 ? warn : accent)), borderRadius: 6, barPercentage: .7 }] } }),
    new Chart($("#c-types"), { type: "bar", options: { ...base(true), plugins: { ...base(true).plugins, tooltip: { ...tooltip, callbacks: { label: (c) => ` ${c.raw} min median` } } } }, data: { labels: types.map((t) => t[0]), datasets: [{ data: types.map((t) => t[1]), backgroundColor: types.map((t) => (t[1] > 90 ? warn : accent2)), borderRadius: 6, barPercentage: .7 }] } }),
    new Chart($("#c-hours"), { type: "bar", options: base(false), data: { labels: hours.map((_, h) => h + ":00"), datasets: [{ data: hours, backgroundColor: hours.map((_, h) => (h >= 22 || h < 6 ? warn : accent)), borderRadius: 4 }] } }),
    new Chart($("#c-routes"), {
      type: "doughnut",
      options: { responsive: true, maintainAspectRatio: false, cutout: "68%", plugins: { tooltip, legend: { position: "right", labels: { usePointStyle: true, pointStyle: "circle", padding: 14, boxWidth: 8 } } } },
      data: { labels: routes.map((r) => r[0]), datasets: [{ data: routes.map((r) => r[1]), backgroundColor: routeColors, borderColor: panel, borderWidth: 3, hoverOffset: 8 }] },
    }),
  ];
}

// ---------- Doubts explorer ----------
const PAGE_SIZE = 15;
let page = 0;

function initExplorer() {
  const filters = [["#f-subject", "subject", "All subjects"], ["#f-type", "doubt_type", "All types"], ["#f-language", "language", "All languages"], ["#f-route", "route_to", "All routes"]];
  filters.forEach(([sel, field, label]) => {
    const s = $(sel);
    s.append(new Option(label, ""));
    [...new Set(DOUBTS.map((d) => d[field]))].sort().forEach((v) => s.append(new Option(v, v)));
    s.addEventListener("change", () => { page = 0; renderTable(); });
  });
  let t;
  $("#q").addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { page = 0; renderTable(); }, 150); });
  $("#prev").addEventListener("click", () => { page--; renderTable(); });
  $("#next").addEventListener("click", () => { page++; renderTable(); });
  renderTable();
}

function explorerRows() {
  const q = $("#q").value.trim().toLowerCase();
  const f = { subject: $("#f-subject").value, doubt_type: $("#f-type").value, language: $("#f-language").value, route_to: $("#f-route").value };
  return DOUBTS.filter((d) => (!q || d.doubt_text.toLowerCase().includes(q) || d.chapter.toLowerCase().includes(q)) && Object.entries(f).every(([k, v]) => !v || d[k] === v)).reverse();
}

function pill(text, color) { const p = el("span", "pill", text); if (color) p.style.setProperty("--c", color); return p; }

function renderTable() {
  const rows = explorerRows();
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  page = Math.min(page, pages - 1);
  const slice = rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
  const body = $("#rows");
  body.replaceChildren();
  if (!slice.length) {
    const tr = el("tr", "empty-row"); const td = el("td", null, "No doubts match these filters."); td.colSpan = 6; tr.append(td); body.append(tr);
  }
  slice.forEach((d, i) => {
    const tr = el("tr");
    tr.style.animationDelay = i * 18 + "ms";
    const td = (child, cls) => { const c = el("td", cls); typeof child === "string" ? (c.textContent = child) : c.append(child); return c; };
    tr.append(td(d.doubt_text), td(d.chapter), td(pill(d.doubt_type, TYPE_COLORS[d.doubt_type])), td(d.language), td((ROUTE_ICONS[d.route_to] || "") + " " + d.route_to), td(d.mins + " min", "num"));
    tr.addEventListener("click", () => openDrawer(d));
    body.append(tr);
  });
  $("#count").textContent = `${rows.length} doubt${rows.length === 1 ? "" : "s"}`;
  $("#page-info").textContent = `Page ${page + 1} of ${pages}`;
  $("#prev").disabled = page === 0;
  $("#next").disabled = page >= pages - 1;
}

function openDrawer(d) {
  const body = $("#drawer-body");
  body.replaceChildren();
  body.append(el("div", "chip", d.doubt_id + " · " + d.created_at), el("p", "quote", d.doubt_text));
  if (d.summary) body.append(el("p", "summary", "AI summary: " + d.summary));
  const kv = (pairs) => {
    const box = el("div", "kv");
    pairs.forEach(([k, v], i) => { const c = el("div"); c.style.animationDelay = i * 40 + "ms"; c.append(el("span", null, k), document.createTextNode(v || "—")); box.append(c); });
    return box;
  };
  body.append(el("div", "section-label", "AI tags"), kv([["Subject", d.subject], ["Chapter", d.chapter], ["Type", d.doubt_type], ["Difficulty", d.difficulty], ["Language", d.language], ["Route to", (ROUTE_ICONS[d.route_to] || "") + " " + d.route_to]]));
  body.append(el("div", "section-label", "Outcome"), kv([["Batch", d.batch], ["Channel", d.channel], ["First reply", d.mins + " min"], ["Resolved", d.resolvedB ? "Yes" : "No"], ["Rating", d.rating ? d.rating + " / 5" : "Not rated"], ["Student", d.student_id]]));
  $("#drawer").classList.add("open"); $("#scrim").classList.add("open");
  $("#drawer").setAttribute("aria-hidden", "false");
}
function closeDrawer() { $("#drawer").classList.remove("open"); $("#scrim").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); }

// ---------- Live triage ----------
let live = false;
const EXAMPLES = [
  "Sir rolling motion me friction ki direction kaise decide kare?",
  "Why does the boiling point of water decrease at high altitude?",
  "My mock test got submitted automatically after 5 minutes, please help",
  "In today's DPP Q3 the answer key says 12 J but the solution video says 24 J",
  "I keep forgetting organic reactions, how should I revise them before boards?",
];

async function initTriage() {
  EXAMPLES.forEach((ex) => {
    const b = el("button", null, ex);
    b.addEventListener("click", () => { $("#doubt-input").value = ex; $("#doubt-input").focus(); });
    $("#examples").append(b);
  });
  $("#tag-btn").addEventListener("click", runTriage);
  onEnter($("#doubt-input"), runTriage);
  $("#triage-hint").textContent = live ? "Enter to send · Shift + Enter for a new line" : "Live triage needs an API key on the server. Set GEMINI_API_KEY and restart app.py.";
  if (!live) $("#tag-btn").disabled = true;
}

async function runTriage() {
  const text = $("#doubt-input").value.trim();
  const hint = $("#triage-hint");
  if (!live) return;
  if (text.length < 3) { hint.textContent = "Write a doubt first."; hint.className = "hint error"; return; }
  const card = $("#result"), btn = $("#tag-btn");
  card.classList.remove("done"); card.classList.add("scanning");
  btn.disabled = true; btn.classList.add("loading"); btn.querySelector("span").textContent = "Scanning…";
  hint.className = "hint"; hint.textContent = "The AI is reading the doubt…";
  try {
    const res = await fetch("/api/tag", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    const out = await res.json();
    if (!res.ok) throw new Error(out.error || "Request failed");
    showTags(out);
    hint.textContent = "Enter to send · Shift + Enter for a new line";
  } catch (e) {
    card.classList.remove("scanning");
    hint.className = "hint error"; hint.textContent = e.message;
  } finally {
    btn.disabled = false; btn.classList.remove("loading"); btn.querySelector("span").textContent = "Tag with AI";
  }
}

function showTags({ tags, model, seconds }) {
  const card = $("#result");
  const box = $("#tags");
  box.replaceChildren();
  box.append(el("div", "tag-summary", tags.summary));
  const grid = el("div", "tag-grid");
  [["Subject", tags.subject], ["Chapter", tags.chapter], ["Type", tags.doubt_type], ["Difficulty", tags.difficulty], ["Language", tags.language]].forEach(([k, v], i) => {
    const c = el("div"); c.style.animationDelay = 80 + i * 90 + "ms";
    c.append(el("span", null, k), el("b", null, v));
    grid.append(c);
  });
  const routeCard = el("div", "route-card");
  routeCard.style.animationDelay = 80 + 5 * 90 + 60 + "ms";
  const info = el("div");
  info.append(el("small", null, "Route this doubt to"), el("strong", null, tags.route_to));
  routeCard.append(el("div", "icon", ROUTE_ICONS[tags.route_to] || "➜"), info);
  box.append(grid, routeCard, el("div", "meta", `Tagged by ${model} in ${seconds}s`));
  card.classList.remove("scanning"); card.classList.add("done");
}

// ---------- Quality + SQL ----------
let qualityDone = false;
function renderQuality() {
  const { v1, v2 } = DATA.eval;
  const bars = $("#acc-bars");
  const latest = v2 || v1;
  if (!latest) {
    bars.replaceChildren(el("p", "muted", "Run classify.py and evaluate.py to see accuracy here."));
  } else {
    $("#eval-model").textContent = latest.model;
    bars.replaceChildren();
    const names = { subject: "Subject", chapter: "Chapter", doubt_type: "Doubt type", language: "Language" };
    Object.entries(names).forEach(([f, label]) => {
      const a1 = v1 && v2 ? v1.accuracy[f] : null, a2 = latest.accuracy[f];
      const row = el("div", "acc-row");
      const top = el("div", "acc-top");
      const right = el("span");
      right.append(el("b", null, a2 + "%"));
      if (a1 != null && a2 - a1 >= 0.1) right.append(el("span", "delta", `+${(a2 - a1).toFixed(1)}`));
      top.append(el("span", null, label), right);
      row.append(top);
      if (a1 != null) { const b1 = el("div", "bar v1"); b1.append(el("i")); row.append(b1); }
      const b2 = el("div", "bar v2"); b2.append(el("i")); row.append(b2);
      bars.append(row);
      requestAnimationFrame(() => requestAnimationFrame(() => {
        if (a1 != null) row.querySelector(".v1 i").style.width = a1 + "%";
        row.querySelector(".v2 i").style.width = a2 + "%";
      }));
    });
    const ul = $("#mistakes");
    ul.replaceChildren();
    latest.mistakes.slice(0, 4).forEach((m) => {
      const li = el("li");
      const meta = el("div", "m-meta");
      meta.append(document.createTextNode(`${m.field.replace("_", " ")}: expected ${m.expected}, AI said `), el("b", null, m.got), document.createTextNode(` · ${m.count}×`));
      li.append(el("div", "m-text", `“${m.text}”`), meta);
      ul.append(li);
    });
    if (!latest.mistakes.length) ul.append(el("li", null, "No mistakes. Every tag matched."));
  }
  if (!qualityDone) { initSql(); qualityDone = true; }
}

function highlightSql(sql) {
  const esc = sql.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return esc
    .replace(/(--.*)/g, '<span class="muted">$1</span>')
    .replace(/('[^']*')/g, '<span class="str">$1</span>')
    .replace(/\b(select|from|where|group by|order by|having|limit|as|case|when|then|else|end|and|or|not|over|within group|desc|asc|filter)\b/gi, '<span class="kw">$1</span>')
    .replace(/\b(count|sum|avg|round|percentile_cont|extract|date_trunc|nullif|cast)\b(?=\()/gi, '<span class="fn">$1</span>')
    .replace(/\b(\d+(?:\.\d+)?)\b/g, '<span class="num">$1</span>');
}

function initSql() {
  const list = $("#sql-list");
  DATA.sql.forEach((q, i) => {
    const li = el("li");
    const b = el("button", i === 0 ? "on" : "", q.title);
    b.addEventListener("click", () => { list.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); showSql(q); });
    li.append(b);
    list.append(li);
  });
  if (DATA.sql.length) showSql(DATA.sql[0]);
}

function showSql(q) {
  const detail = document.querySelector(".sql-detail");
  detail.style.animation = "none"; void detail.offsetWidth; detail.style.animation = "";
  $("#sql-code").innerHTML = highlightSql(q.sql);  // escaped above; SQL comes from our own file
  const table = $("#sql-table");
  table.replaceChildren();
  const thead = el("thead"), hr = el("tr");
  q.columns.forEach((c) => hr.append(el("th", null, c)));
  thead.append(hr);
  const tbody = el("tbody");
  q.rows.forEach((r) => { const tr = el("tr"); r.forEach((v) => tr.append(el("td", typeof v === "number" ? "num" : "", v == null ? "—" : String(v)))); tbody.append(tr); });
  table.append(thead, tbody);
}

// ---------- Ask a doubt (student chat) ----------
let chatBusy = false;
let pendingPhoto = null;  // {mime, data (base64), url (for preview), kb}
let photosOn = false;

// ---------- Photo doubts ----------
// Phone photos are often 3-8 MB. Shrink to at most 1600px and re-encode as JPEG in the browser:
// still sharp enough to read small print, usually 150-500 KB, so uploads are fast on mobile data.
async function shrinkPhoto(file) {
  if (!file || !file.type.startsWith("image/")) throw new Error("Please choose an image file (JPG, PNG or WebP).");
  if (file.size > 25 * 1024 * 1024) throw new Error("That photo is too large.");
  let bmp;
  try { bmp = await createImageBitmap(file, { imageOrientation: "from-image" }); }
  catch (e) { throw new Error("This photo format isn't supported. Please send a JPG or PNG (or take a screenshot)."); }
  const scale = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bmp.width * scale); canvas.height = Math.round(bmp.height * scale);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, canvas.width, canvas.height);  // transparent PNGs -> white, not black
  ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
  bmp.close && bmp.close();
  const url = canvas.toDataURL("image/jpeg", 0.85);
  const data = url.slice(url.indexOf(",") + 1);
  return { mime: "image/jpeg", data, url, kb: Math.round(data.length * 0.75 / 1024), w: canvas.width, h: canvas.height };
}

async function attachPhoto(file) {
  if (!photosOn || chatBusy) return;
  try {
    pendingPhoto = await shrinkPhoto(file);
  } catch (e) { showComposerNote(e.message); return; }
  $("#attach-thumb").src = pendingPhoto.url;
  $("#attach-meta").textContent = `${pendingPhoto.w}×${pendingPhoto.h} · ${pendingPhoto.kb} KB · add a note (e.g. "Q3 only") or just send`;
  $("#attach-preview").hidden = false;
  $("#ask-input").focus();
}

// ---------- Webcam ----------
let camStream = null;
async function openCamera() {
  if (!photosOn || chatBusy) return;
  const msg = $("#cam-msg"), video = $("#cam-video");
  msg.textContent = "Starting camera… If your browser asks, click Allow.";
  $("#cam-snap").disabled = true;
  $("#cam").hidden = false;
  try {
    // Rear camera on phones; on a laptop this is simply the webcam
    camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false });
    if ($("#cam").hidden) return closeCamera();  // closed while waiting for permission
    video.srcObject = camStream;
    await video.play().catch(() => {});
    msg.textContent = "";
    $("#cam-snap").disabled = false;
    $("#cam-snap").focus();
  } catch (e) {
    msg.textContent =
      e.name === "NotAllowedError" ? "Camera permission is blocked. Click the camera or lock icon in the address bar, allow the camera, and try again. Or close this and upload an image instead." :
      e.name === "NotFoundError" || e.name === "OverconstrainedError" ? "No camera found on this device. Close this and upload an image, or paste a screenshot with Ctrl+V." :
      e.name === "NotReadableError" ? "The camera is being used by another app (Zoom, Meet…). Close that app and try again." :
      "Couldn't start the camera. Close this and upload an image instead.";
  }
}

function closeCamera() {
  if (camStream) { camStream.getTracks().forEach((t) => t.stop()); camStream = null; }
  $("#cam-video").srcObject = null;
  $("#cam").hidden = true;
}

function snapPhoto() {
  const video = $("#cam-video");
  if (!video.videoWidth) return;
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth; canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0);
  canvas.toBlob((blob) => { closeCamera(); if (blob) attachPhoto(blob); }, "image/jpeg", 0.92);
}

function clearPhoto() {
  pendingPhoto = null;
  $("#attach-preview").hidden = true;
  $("#attach-thumb").removeAttribute("src");
  $("#attach-input").value = "";
}

let noteTimer;
function showComposerNote(msg) {
  const hint = $("#composer-hint"), old = hint.dataset.base || hint.textContent;
  hint.dataset.base = old;
  hint.textContent = msg; hint.style.color = "var(--warn)";
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => { hint.textContent = old; hint.style.color = ""; }, 5000);
}

// A saved photo doubt is stored as: [student note]\n[Photo of question] ...\n[Diagram] ...
function splitPhotoQuestion(q) {
  const i = q.indexOf("[Photo of question]");
  if (i < 0) return { note: q, read: "", diagram: "" };
  const rest = q.slice(i + "[Photo of question]".length);
  const d = rest.indexOf("\n[Diagram]");
  return { note: q.slice(0, i).trim(), read: (d < 0 ? rest : rest.slice(0, d)).trim(), diagram: d < 0 ? "" : rest.slice(d + 10).trim() };
}

function photoImg(src, cls) {
  const img = el("img", cls || "photo-thumb");
  img.src = src; img.alt = "Photo of the question"; img.loading = "lazy";
  img.addEventListener("click", () => window.open(src, "_blank", "noopener"));
  return img;
}

function userMessage(text, photoSrc) {
  const um = el("div", "msg user");
  if (!photoSrc) { um.append(el("div", "bubble", text)); return um; }
  const stack = el("div", "stack");
  stack.append(photoImg(photoSrc));
  if (text) stack.append(el("div", "bubble", text));
  um.append(stack);
  return um;
}

function photoReadBox(read, diagram) {
  const det = el("details", "photo-read");
  det.append(el("summary", null, "📷 Read from your photo"), el("p", null, read));
  if (diagram) det.append(el("p", "diagram", "Diagram: " + diagram));
  return det;
}
const STARTERS = [
  ["Physics · Hinglish", "Electric field conductor ke andar zero kyu hota hai?"],
  ["Maths · numerical", "How do I evaluate lim x→0 (sin x − x)/x³ without L'Hospital?"],
  ["Chemistry · concept", "Why is the benzylic carbocation more stable than a tertiary one?"],
  ["Study plan", "3 months left for JEE Main and I have a big backlog. What should I do?"],
];

function escapeHtml(t) { return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }

// ---------- Markdown ----------
// Small, safe renderer: every piece of text is HTML-escaped first, then a few patterns are allowed.
// Handles what chat models write: headings, lists, **bold**, *italics*, `code`, ``` code blocks ```,
// tables, > quotes, --- rules and [links](https://…).
function inlineMd(t) {
  // `code` spans are kept as they are; formatting applies only outside them
  return escapeHtml(t).split(/(`[^`]+`)/g).map((part, i) => {
    if (i % 2) return `<code>${part.slice(1, -1)}</code>`;
    return part
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s.,!?:;)]|$)/g, "$1<em>$2</em>")
      .replace(/~~([^~]+)~~/g, "<del>$1</del>")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  }).join("");
}
const TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const cells = (row) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

function renderMd(src) {
  const lines = String(src || "").replace(/\r/g, "").split("\n");
  let html = "", list = null, para = [], quote = [];
  const flushPara = () => {
    if (!para.length) return;
    const quick = /^(\*\*)?\s*quick check/i.test(para[0]);
    html += `<p${quick ? ' class="quick-check"' : ""}>${para.map(inlineMd).join("<br>")}</p>`;
    para = [];
  };
  const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
  const flushQuote = () => { if (quote.length) { html += `<blockquote>${renderMd(quote.join("\n"))}</blockquote>`; quote = []; } };
  const flushAll = () => { flushPara(); closeList(); flushQuote(); };
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i], line = raw.trimEnd();
    const fence = line.match(/^\s*(```|~~~)\s*([\w+#.-]*)/);
    if (fence) {
      flushAll();
      const code = [];
      for (i++; i < lines.length && !lines[i].trim().startsWith(fence[1]); i++) code.push(lines[i]);
      html += `<div class="code-wrap"><div class="code-bar"><span>${escapeHtml(fence[2] || "code")}</span>` +
              `<button type="button" class="code-copy">Copy</button></div><pre><code>${escapeHtml(code.join("\n"))}</code></pre></div>`;
      continue;
    }
    if (line.includes("|") && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]) && lines[i + 1].includes("-")) {
      flushAll();
      let t = `<div class="table-wrap md-table"><table><thead><tr>${cells(line).map((c) => `<th>${inlineMd(c)}</th>`).join("")}</tr></thead><tbody>`;
      for (i += 2; i < lines.length && lines[i].includes("|") && lines[i].trim(); i++) {
        t += `<tr>${cells(lines[i]).map((c) => `<td>${inlineMd(c)}</td>`).join("")}</tr>`;
      }
      i--;
      html += t + "</tbody></table></div>";
      continue;
    }
    const q = line.match(/^\s*>\s?(.*)/);
    if (q) { flushPara(); closeList(); quote.push(q[1]); continue; }
    flushQuote();
    if (!line.trim()) { flushPara(); closeList(); continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { flushPara(); closeList(); html += "<hr>"; continue; }
    const h = line.match(/^(#{1,4})\s+(.*)/);
    if (h) { flushPara(); closeList(); html += `<${h[1].length <= 2 ? "h3" : "h4"}>${inlineMd(h[2])}</${h[1].length <= 2 ? "h3" : "h4"}>`; continue; }
    const ul = line.match(/^\s*[-*•]\s+(.*)/), ol = line.match(/^\s*(\d+)[.)]\s+(.*)/);
    if (ul || ol) {
      flushPara();
      const kind = ul ? "ul" : "ol";
      if (list !== kind) { closeList(); html += kind === "ol" && ol[1] !== "1" ? `<ol start="${+ol[1]}">` : `<${kind}>`; list = kind; }
      html += `<li>${inlineMd(ul ? ul[1] : ol[2])}</li>`;
      continue;
    }
    if (list && /^\s{2,}/.test(raw)) { html = html.replace(/<\/li>$/, `<br>${inlineMd(line.trim())}</li>`); continue; }
    closeList();
    para.push(line);
  }
  flushAll();
  return html;
}

// Copy buttons on code blocks (anywhere answers are shown)
document.addEventListener("click", async (e) => {
  const b = e.target.closest(".code-copy");
  if (!b) return;
  try { await navigator.clipboard.writeText(b.closest(".code-wrap").querySelector("code").textContent); b.textContent = "Copied"; }
  catch (err) { b.textContent = "Copy failed"; }
  setTimeout(() => (b.textContent = "Copy"), 1500);
});

const ICON = {
  up: '<svg viewBox="0 0 24 24"><path d="M7 11v9H4v-9zM7 11l4-8a2 2 0 012 2v4h5.5a2 2 0 012 2.3l-1.2 7A2 2 0 0117.3 20H7"/></svg>',
  down: '<svg viewBox="0 0 24 24"><path d="M17 13V4h3v9zM17 13l-4 8a2 2 0 01-2-2v-4H5.5a2 2 0 01-2-2.3l1.2-7A2 2 0 016.7 4H17"/></svg>',
  copy: '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 012-2h8"/></svg>',
  regen: '<svg viewBox="0 0 24 24"><path d="M20 11a8 8 0 10-2.3 5.7M20 4v7h-7"/></svg>',
  edit: '<svg viewBox="0 0 24 24"><path d="M12 20h9M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z"/></svg>',
  trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>',
};
const ROUTE_BANNER = {
  "Subject teacher": ["teacher", "👩‍🏫", "Also sent to a subject teacher", "This one is tricky, so a teacher will double-check the answer."],
  "Tech support": ["", "🛠️", "Ticket raised for Tech support", "Our support team will follow up on this issue."],
  "Content team": ["", "📝", "Reported to the Content team", "Thanks for flagging it. The team will review and fix it."],
};

// ---------- Conversations ----------
let convId = null;      // the conversation on screen (null = a new chat, created on the first question)
let convos = [];        // [{id, title, updated_at, turns}]
let controller = null;  // AbortController of the answer being written (Stop button)

const api = async (url, body) => {
  const res = await fetch(url, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (res.status === 401) { location.replace("/login.html"); throw new Error("Please log in."); }
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(out.error || "The server did not answer.");
  return out;
};

async function loadConvos() {
  try { convos = (await api("/api/conversations")).conversations; } catch (e) { return; }
  renderConvos();
}

function convoGroup(ts) {
  const day = 86400000, start = new Date().setHours(0, 0, 0, 0), t = ts * 1000;
  if (t >= start) return "Today";
  if (t >= start - day) return "Yesterday";
  if (t >= start - 7 * day) return "Previous 7 days";
  if (t >= start - 30 * day) return "Previous 30 days";
  return "Older";
}

function renderConvos() {
  const box = $("#convo-list");
  box.replaceChildren();
  if (!convos.length) { box.append(el("p", "convo-empty", "Your chats will show up here.")); return; }
  let group = null;
  convos.forEach((c) => {
    const g = convoGroup(c.updated_at);
    if (g !== group) { group = g; box.append(el("div", "convo-group", g)); }
    const item = el("div", "convo" + (c.id === convId ? " on" : ""));
    item.dataset.id = c.id;
    const open = el("button", "convo-open", c.title);
    open.type = "button"; open.title = c.title;
    open.addEventListener("click", () => openConvo(c.id));
    const tool = (html, label, fn) => { const b = el("button", "convo-act"); b.type = "button"; b.innerHTML = html; b.title = label; b.setAttribute("aria-label", `${label}: ${c.title}`); b.addEventListener("click", (e) => { e.stopPropagation(); fn(); }); return b; };
    item.append(open, tool(ICON.edit, "Rename", () => renameConvo(c, item)), tool(ICON.trash, "Delete", () => deleteConvo(c)));
    box.append(item);
  });
}

function setTitle(title) {
  $("#chat-title").textContent = title || "New chat";
  document.title = title ? `${title} · Doubt Radar` : "Doubt Radar";
}

function setConvHash(id) {
  history.replaceState(null, "", id ? `#c/${id}` : "#ask");
  route();
}

function stopAnswer() { if (controller) controller.abort(); }

function newChat() {
  stopAnswer();
  convId = null;
  $("#messages").replaceChildren();
  $("#chat-empty").style.display = "";
  setTitle("");
  setConvHash(null);
  renderConvos();
  closeConvosPanel();
  $("#ask-input").focus();
}

async function openConvo(id) {
  closeConvosPanel();
  if (id === convId && $("#messages").childElementCount) { setConvHash(id); return; }
  stopAnswer();
  convId = id;
  renderConvos();
  setConvHash(id);
  const box = $("#messages");
  box.replaceChildren(el("p", "empty-note", "Loading…"));
  $("#chat-empty").style.display = "none";
  let conv;
  try { conv = await api(`/api/conversation?id=${encodeURIComponent(id)}`); }
  catch (e) { if (convId === id) { showComposerNote(e.message); newChat(); } return; }
  if (convId !== id) return;  // the student clicked another chat meanwhile
  box.replaceChildren();
  setTitle(conv.title);
  conv.chats.forEach((c) => renderSavedChat(c, box));
  markLastAnswer();
  requestAnimationFrame(() => scrollDown(true));
}

function renameConvo(c, item) {
  const input = el("input", "convo-rename");
  input.value = c.title; input.maxLength = 80; input.setAttribute("aria-label", "New name for this chat");
  const open = item.querySelector(".convo-open");
  open.replaceWith(input);
  input.focus(); input.select();
  let done = false;
  const finish = async (save) => {
    if (done) return; done = true;
    const title = input.value.trim();
    if (save && title && title !== c.title) {
      try { await api("/api/conversations/rename", { id: c.id, title }); c.title = title; if (c.id === convId) setTitle(title); }
      catch (e) { showComposerNote(e.message); }
    }
    renderConvos();
  };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(true); if (e.key === "Escape") { e.stopPropagation(); finish(false); } });
  input.addEventListener("blur", () => finish(true));
}

async function deleteConvo(c) {
  if (!confirm(`Delete "${c.title}"? This removes the whole chat.`)) return;
  try { await api("/api/conversations/delete", { id: c.id }); } catch (e) { showComposerNote(e.message); return; }
  convos = convos.filter((x) => x.id !== c.id);
  if (c.id === convId) newChat(); else renderConvos();
}

function upsertConvo(id, title) {
  const now = Math.floor(Date.now() / 1000);
  const old = convos.find((c) => c.id === id);
  convos = [{ ...(old || { turns: 0 }), id, title: title || (old && old.title) || "New chat", updated_at: now }, ...convos.filter((c) => c.id !== id)];
  renderConvos();
}

// Phones: the chat list is a slide-in panel
function openConvosPanel() { document.body.classList.add("convos-open"); }
function closeConvosPanel() { document.body.classList.remove("convos-open"); }

// ---------- Chat ----------
function initChat() {
  STARTERS.forEach(([label, q], i) => {
    const b = el("button");
    b.style.animationDelay = 250 + i * 70 + "ms";
    b.append(el("small", null, label), el("span", null, q));
    b.addEventListener("click", () => ask(q));
    $("#starters").append(b);
  });
  $("#new-chat").addEventListener("click", newChat);
  $("#new-chat-2").addEventListener("click", newChat);
  $("#convos-toggle").addEventListener("click", openConvosPanel);
  $("#convos-scrim").addEventListener("click", closeConvosPanel);
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && (e.key === "o" || e.key === "O")) { e.preventDefault(); newChat(); }
    if (e.key === "Escape") closeConvosPanel();
  });
  const input = $("#ask-input");
  const grow = () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 180) + "px"; };
  input.addEventListener("input", grow);
  const send = () => {
    if (chatBusy) return stopAnswer();  // the send button is a Stop button while answering
    const q = input.value.trim();
    if ((q || pendingPhoto) && live) {
      if (!pendingPhoto && q.length < 3) return;
      const photo = pendingPhoto;
      input.value = ""; grow(); clearPhoto(); ask(q, photo);
    }
  };
  onEnter(input, () => { if (!chatBusy) send(); });
  $("#composer").addEventListener("submit", (e) => { e.preventDefault(); send(); });

  // Photo doubts: webcam, file upload, paste a screenshot, or drag and drop.
  // A plain <input type=file> only offers the camera on phones; on a PC it just opens a file dialog,
  // so the button opens a small menu with a real webcam option (getUserMedia, needs HTTPS or localhost).
  const menu = $("#attach-menu");
  const canWebcam = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  // Laptops/PCs (mouse or trackpad) get a "+" for uploading files, with "Upload" listed first.
  // Phones/tablets (touch only) keep the camera button, with "Take a photo" first.
  const touchOnly = matchMedia("(hover: none) and (pointer: coarse)");
  const setDevice = () => {
    const desktop = !touchOnly.matches, btn = $("#attach-btn");
    btn.classList.toggle("desktop", desktop);
    const label = desktop ? "Upload a file (image of your question)" : "Attach a photo of the question";
    btn.setAttribute("aria-label", label); btn.title = label;
    const cam = $("#menu-camera"), up = $("#menu-upload");
    cam.querySelector("span").firstChild.textContent = desktop ? "Take a photo with webcam" : "Take a photo";
    cam.querySelector("small").textContent = desktop ? "Use your laptop camera" : "Use your phone camera";
    up.querySelector("span").firstChild.textContent = desktop ? "Upload a file" : "Upload an image";
    up.querySelector("small").textContent = desktop ? "JPG, PNG or WebP from your computer · or paste a screenshot (Ctrl+V)" : "From your gallery";
    if (desktop) menu.prepend(up); else menu.prepend(cam);
    input.placeholder = desktop ? "Message the AI tutor, or press + to upload a photo of the question…" : "Message the AI tutor…";
    $("#composer-hint").textContent = desktop
      ? "Enter to send · Shift + Enter for a new line · + to upload, or paste/drop an image"
      : "Tap 📷 to send a photo of your question";
  };
  setDevice();
  touchOnly.addEventListener("change", setDevice);
  const firstItem = () => menu.querySelector("button");
  const closeMenu = () => { menu.hidden = true; $("#attach-btn").setAttribute("aria-expanded", "false"); };
  $("#attach-btn").setAttribute("aria-haspopup", "menu");
  $("#attach-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    if (!canWebcam) return $("#attach-input").click();
    menu.hidden = !menu.hidden;
    $("#attach-btn").setAttribute("aria-expanded", String(!menu.hidden));
    if (!menu.hidden) firstItem().focus();
  });
  document.addEventListener("click", (e) => { if (!menu.hidden && !menu.contains(e.target)) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenu(); closeCamera(); } });
  $("#menu-upload").addEventListener("click", () => { closeMenu(); $("#attach-input").click(); });
  $("#menu-camera").addEventListener("click", () => { closeMenu(); openCamera(); });
  $("#cam-cancel").addEventListener("click", closeCamera);
  $("#cam-snap").addEventListener("click", snapPhoto);
  $("#cam").addEventListener("click", (e) => { if (e.target.id === "cam") closeCamera(); });
  $("#attach-input").addEventListener("change", (e) => attachPhoto(e.target.files[0]));
  $("#attach-remove").addEventListener("click", clearPhoto);
  input.addEventListener("paste", (e) => {
    const item = [...(e.clipboardData?.items || [])].find((it) => it.type.startsWith("image/"));
    if (item) { e.preventDefault(); attachPhoto(item.getAsFile()); }
  });
  const comp = $("#composer");
  ["dragenter", "dragover"].forEach((t) => comp.addEventListener(t, (e) => { if (photosOn) { e.preventDefault(); comp.classList.add("dragging"); } }));
  ["dragleave", "drop"].forEach((t) => comp.addEventListener(t, () => comp.classList.remove("dragging")));
  comp.addEventListener("drop", (e) => { e.preventDefault(); attachPhoto(e.dataTransfer.files[0]); });
}

/* Enter sends, Shift+Enter adds a new line. Works with input methods (IBus on Linux, IME):
   we track composition ourselves instead of trusting e.isComposing, and as a backup we catch
   the line break the browser is about to insert (some keyboards don't report key "Enter"). */
function onEnter(textarea, action) {
  let composing = false, shift = false;
  textarea.addEventListener("compositionstart", () => (composing = true));
  textarea.addEventListener("compositionend", () => (composing = false));
  textarea.addEventListener("keyup", (e) => { shift = e.shiftKey; });
  textarea.addEventListener("keydown", (e) => {
    shift = e.shiftKey;
    if ((e.key === "Enter" || e.keyCode === 13) && !e.shiftKey && !composing) { e.preventDefault(); action(); }
  });
  textarea.addEventListener("beforeinput", (e) => {
    if ((e.inputType === "insertLineBreak" || e.inputType === "insertParagraph") && !shift && !composing) { e.preventDefault(); action(); }
  });
}

function setChatLive(on) {
  $("#send-btn").disabled = !on;
  $("#attach-btn").disabled = !(on && photosOn);
  if (!photosOn) $("#attach-btn").hidden = true;
  $("#ask-input").disabled = !on;
  document.querySelectorAll("#starters button").forEach((b) => (b.disabled = !on));
  if (!on) $("#composer-hint").textContent = "The AI tutor needs the server and an API key: set GEMINI_API_KEY, then run python app.py";
}

function setBusy(on) {
  chatBusy = on;
  const b = $("#send-btn");
  b.classList.toggle("stop", on);
  b.disabled = !live;
  const label = on ? "Stop answering" : "Send";
  b.setAttribute("aria-label", label); b.title = label;
  document.querySelectorAll(".msg-foot .regen").forEach((x) => (x.disabled = on));
}

function nearBottom() { const s = $("#chat-scroll"); return s.scrollHeight - s.scrollTop - s.clientHeight < 140; }
function scrollDown(force) { const s = $("#chat-scroll"); if (force || nearBottom()) s.scrollTop = s.scrollHeight; }

// Only the newest answer can be regenerated
function markLastAnswer() {
  const all = [...document.querySelectorAll("#messages .msg.ai")];
  all.forEach((m, i) => m.classList.toggle("last", i === all.length - 1));
}

/* One turn of the conversation. opts.regenerate: answer the last question again in place (opts.am).
   opts.am: an existing AI message to fill (used by "Try again"). */
async function ask(question, photo, opts = {}) {
  if (chatBusy || (!opts.regenerate && !photo && question.length < 3)) return;
  controller = new AbortController();
  const myConv = convId;
  let turnConv = convId;  // this turn's conversation (set by the server for a new chat)
  setBusy(true);
  $("#chat-empty").style.display = "none";

  if (!opts.am) $("#messages").append(userMessage(question, photo && photo.url));
  const am = opts.am || el("div", "msg ai");
  const keepPhotoRead = opts.regenerate && am.querySelector(".photo-read");
  am.replaceChildren();
  const body = el("div", "body");
  const chips = el("div", "chips");
  const stage = el("div", "stage");
  stage.innerHTML = '<span class="dots"><i></i><i></i><i></i></span><span></span>';
  stage.lastElementChild.textContent = photo ? "Reading your photo…" : opts.regenerate ? "Writing a new answer…" : "Understanding your doubt…";
  const answer = el("div", "answer streaming");
  if (keepPhotoRead) body.append(keepPhotoRead);
  body.append(chips, stage, answer);
  am.append(el("div", "avatar"), body);
  if (!opts.am) $("#messages").append(am);
  markLastAnswer();
  scrollDown(true);

  let text = "", pending = false, failed = null, done = null, canRetry = true, stopped = false, chatId = null;
  const paint = () => { pending = false; answer.innerHTML = renderMd(text); scrollDown(); };
  try {
    const payload = { question, conversation_id: convId };
    if (opts.regenerate) payload.regenerate = true;
    if (photo) payload.image = { mime: photo.mime, data: photo.data };
    const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), signal: controller.signal });
    if (res.status === 401) { location.replace("/login.html"); return; }
    if (!res.ok || !res.body) { const j = await res.json().catch(() => ({})); throw new Error(j.error || "The server did not answer."); }
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done: end } = await reader.read();
      if (end) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const block = buf.slice(0, i); buf = buf.slice(i + 2);
        const ev = (block.match(/^event: (.*)$/m) || [])[1];
        const data = JSON.parse((block.match(/^data: (.*)$/m) || [, "{}"])[1]);
        if (ev === "conversation") {
          turnConv = data.id;
          if (data.new && convId === myConv) { convId = data.id; setTitle(data.title); setConvHash(data.id); }
          upsertConvo(data.id, data.title);
        } else if (ev === "photo") {
          body.insertBefore(photoReadBox(data.question_text, data.diagram), chips);
          stage.lastElementChild.textContent = "Understanding your doubt…";
        } else if (ev === "tags") {
          chips.replaceChildren();
          body.querySelectorAll(".route-banner").forEach((x) => x.remove());
          showChipsAndBanner(data, chips, body, answer);
          if (stage.isConnected) stage.lastElementChild.textContent = "Writing the answer…";
        } else if (ev === "status") {
          if (stage.isConnected) stage.lastElementChild.textContent = data.text;
        } else if (ev === "delta") {
          if (stage.isConnected) stage.remove();
          text += data.text;
          if (!pending) { pending = true; requestAnimationFrame(paint); }
        } else if (ev === "done") { done = data; chatId = data.chat_id; }
        else if (ev === "error") { failed = data.error; canRetry = data.retry !== false; chatId = data.chat_id || null; }
      }
    }
    if (!done && !failed) failed = "The answer was cut off. Please try again.";
  } catch (e) {
    if (e.name === "AbortError") stopped = true;
    else failed = e.message === "Failed to fetch" ? "Can't reach the server. Is python app.py still running?" : e.message;
  }

  paint();
  answer.classList.remove("streaming");
  if (stage.isConnected) stage.remove();
  const stillHere = turnConv !== null && convId === turnConv;
  if (stopped && !text) {
    body.append(el("p", "muted stopped-note", "Stopped."));
  } else if (failed && !text) {
    const box = el("div", "error-box");
    box.append(el("span", null, failed));
    if (canRetry) {
      const retry = el("button", null, "Try again");
      retry.addEventListener("click", () => {
        if (chatBusy) return;
        if (opts.regenerate) ask(question, null, { regenerate: true, am });
        else { am.previousElementSibling && am.previousElementSibling.remove(); am.remove(); ask(question, photo); }
      });
      box.append(retry);
    }
    body.append(box);
  } else {
    if (stopped) answer.append(el("p", "muted stopped-note", "Stopped."));
    else if (failed) answer.append(el("p", "muted", "(" + failed + ")"));
    // A stopped answer is saved on the server, but its id comes only with "done": rate it after a reload
    body.append(answerFooter(text, chatId, null, done ? `${done.model} · ${done.seconds}s` : ""));
  }
  controller = null;
  setBusy(false);
  if (stillHere) { markLastAnswer(); scrollDown(); }
  if (turnConv && (text || done)) upsertConvo(turnConv, (done && done.title) || undefined);
  if (stopped) loadConvos();  // the server may have created the chat just before Stop
  $("#ask-input").focus();
}

function showChipsAndBanner(tags, chips, body, before) {
  [[tags.subject], [tags.chapter], [tags.doubt_type, TYPE_COLORS[tags.doubt_type]], [tags.language]].forEach(([t, c], k) => {
    if (!t || t === "Other" || t === "Not academic") return;
    const p = pill(t, c); p.style.animationDelay = k * 70 + "ms"; chips.append(p);
  });
  const rb = ROUTE_BANNER[tags.route_to];
  if (rb) {
    const b = el("div", "route-banner " + rb[0]);
    const info = el("div"); info.append(el("b", null, rb[2]), el("span", null, rb[3]));
    b.append(el("div", "icon", rb[1]), info);
    body.insertBefore(b, before);
  }
}

function answerFooter(text, chatId, rated, metaText) {
  const foot = el("div", "msg-foot");
  const btn = (html, label, cls) => { const b = el("button", cls); b.type = "button"; b.innerHTML = html; b.setAttribute("aria-label", label); b.title = label; return b; };
  const copy = btn(ICON.copy, "Copy answer"), up = btn(ICON.up, "Helpful"), down = btn(ICON.down, "Not helpful");
  const regen = btn(ICON.regen, "Regenerate answer", "regen");
  const rate = (rating, b, silent) => {
    if (foot.dataset.rated || !chatId) return;
    foot.dataset.rated = rating;
    b.classList.add("picked");
    [up, down].forEach((x) => (x.disabled = true));
    if (silent) return;
    fetch("/api/feedback", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ chat_id: chatId, rating }) }).catch(() => {});
    meta.textContent = rating === "up" ? "Thanks! Glad it helped." : "Thanks. This helps us improve the tutor.";
  };
  up.addEventListener("click", () => rate("up", up));
  down.addEventListener("click", () => rate("down", down));
  copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(text); copy.classList.add("picked"); copy.title = "Copied"; setTimeout(() => { copy.classList.remove("picked"); copy.title = "Copy answer"; }, 1500); } catch (e) { /* clipboard blocked */ }
  });
  regen.addEventListener("click", () => { if (!chatBusy && convId) ask(null, null, { regenerate: true, am: foot.closest(".msg.ai") }); });
  const meta = el("span", "meta-r", metaText || "");
  foot.append(copy, up, down, regen, meta);
  if (rated) rate(rated, rated === "up" ? up : down, true);
  if (!chatId) [up, down].forEach((x) => (x.disabled = true));
  return foot;
}

// One saved turn of a conversation
function renderSavedChat(c, container) {
  const q = c.has_image ? splitPhotoQuestion(c.question) : null;
  const um = userMessage(q ? q.note : c.question, c.has_image ? `/api/image?chat_id=${encodeURIComponent(c.id)}` : null);
  const am = el("div", "msg ai");
  const body = el("div", "body");
  const chips = el("div", "chips");
  const answer = el("div", "answer");
  answer.innerHTML = renderMd(c.answer);
  if (q && q.read) body.append(photoReadBox(q.read, q.diagram));
  body.append(chips, answer);
  showChipsAndBanner(c.tags || {}, chips, body, answer);
  body.append(answerFooter(c.answer, c.id, c.rating, new Date(c.created_at * 1000).toLocaleString()));
  am.append(el("div", "avatar"), body);
  container.append(um, am);
}

// Open the chat named in the address (#c/12), e.g. after a reload
function convFromHash() { const m = location.hash.match(/^#c\/(\d+)$/); return m ? +m[1] : null; }
async function initConvos() {
  await loadConvos();
  const id = convFromHash();
  if (id) openConvo(id);
  window.addEventListener("hashchange", () => { const h = convFromHash(); if (h && h !== convId) openConvo(h); });
}

// ---------- Users & history (admin) ----------
const fmtDate = (ts) => (ts ? new Date(ts * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "never");
let selectedUser = null;

async function loadUsers() {
  const res = await fetch("/api/admin/users");
  if (!res.ok) return;
  const { users } = await res.json();
  const list = $("#user-list");
  list.replaceChildren();
  $("#user-count").textContent = `${users.length} account${users.length === 1 ? "" : "s"}`;
  users.forEach((u, i) => {
    const b = el("button", "user-item" + (u.role === "admin" ? " admin" : "") + (selectedUser === u.id ? " on" : ""));
    b.style.animationDelay = i * 35 + "ms";
    const info = el("div");
    info.append(el("b", null, u.username), el("small", null, `${u.role} · last active ${fmtDate(u.last_active)}`));
    b.append(el("div", "av", u.username[0].toUpperCase()), info, el("span", "count", `${u.questions} Q`));
    b.addEventListener("click", () => {
      list.querySelectorAll(".user-item").forEach((x) => x.classList.toggle("on", x === b));
      showUserHistory(u);
    });
    list.append(b);
  });
}

async function showUserHistory(u) {
  selectedUser = u.id;
  $("#history-title").textContent = `${u.username}'s chats`;
  const stats = $("#history-stats");
  stats.replaceChildren(pill(`${u.questions} questions`), pill(`👍 ${u.ups || 0}`, "var(--good)"), pill(`👎 ${u.downs || 0}`, "var(--warn)"));
  const box = $("#history");
  box.replaceChildren(el("p", "empty-note", "Loading…"));
  const res = await fetch(`/api/admin/chats?user_id=${encodeURIComponent(u.id)}`);
  const { chats } = res.ok ? await res.json() : { chats: [] };
  box.replaceChildren();
  if (!chats.length) { box.append(el("p", "empty-note", "No questions yet.")); return; }
  chats.slice().reverse().forEach((c, i) => {
    const item = el("div", "h-item");
    item.style.animationDelay = Math.min(i, 10) * 40 + "ms";
    const meta = el("div", "h-meta");
    meta.append(el("span", null, fmtDate(c.created_at)));
    const t = c.tags || {};
    [[t.subject], [t.chapter], [t.doubt_type, TYPE_COLORS[t.doubt_type]], [t.language], [t.route_to && (ROUTE_ICONS[t.route_to] || "") + " " + t.route_to]]
      .forEach(([v, col]) => { if (v && v !== "Other" && v !== "Not academic") meta.append(pill(v, col)); });
    if (c.rating) meta.append(el("span", c.rating === "up" ? "rating-up" : "rating-down", c.rating === "up" ? "👍 helpful" : "👎 not helpful"));
    const det = el("details");
    det.append(el("summary", null, "Show AI answer"));
    const ans = el("div", "answer");
    ans.innerHTML = renderMd(c.answer);
    det.append(ans);
    if (c.has_image) item.append(photoImg(`/api/image?chat_id=${encodeURIComponent(c.id)}`, "photo-thumb h-photo"));
    item.append(el("div", "h-q", c.question), meta, det);
    box.append(item);
  });
}

function initUsersAdmin() {
  $("#new-user").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("#nu-msg");
    const body = { username: $("#nu-name").value.trim(), password: $("#nu-pass").value, role: $("#nu-role").value };
    const res = await fetch("/api/admin/users", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const out = await res.json().catch(() => ({}));
    msg.className = "new-user-msg" + (res.ok ? "" : " error");
    msg.textContent = res.ok ? `Created ${body.role} "${body.username}".` : out.error || "Could not create the account.";
    if (res.ok) { $("#nu-name").value = ""; $("#nu-pass").value = ""; loadUsers(); }
  });
}

function loadScript(src) {
  return new Promise((resolve, reject) => { const sc = document.createElement("script"); sc.src = src; sc.onload = resolve; sc.onerror = reject; document.body.append(sc); });
}

// ---------- Boot ----------
async function boot() {
  let me;
  try {
    const res = await fetch("/api/me");
    if (res.status === 401) { location.replace("/login.html"); return; }
    me = await res.json();
  } catch (e) {
    document.body.classList.remove("booting");
    $("#composer-hint").textContent = "Can't reach the server. Start it with: python app.py";
    return;
  }
  ME = me.user;
  live = me.ai.live;
  photosOn = !!me.ai.photos;
  document.body.classList.toggle("is-admin", ME.role === "admin");
  $("#me-av").textContent = ME.username[0].toUpperCase();
  $("#me-name").textContent = ME.username;
  $("#me-role").textContent = ME.role;
  $("#status").classList.add(live ? "live" : "off");
  $("#status-text").textContent = live ? `AI live · ${me.ai.answer_model}` : "AI offline (no key)";
  $("#logout-btn").addEventListener("click", async () => {
    await fetch("/api/logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).catch(() => {});
    location.replace("/login.html");
  });

  initTheme();
  initChat();
  setChatLive(live);
  if (ME.role === "admin") {
    initTriage();
    initUsersAdmin();
    try {
      await loadScript("data.js");
      DATA = window.DOUBT_DATA;
      DOUBTS = toDoubts(DATA);
      initBatchFilter();
      initExplorer();
    } catch (e) { console.warn("Analytics data not available. Run python build_app.py", e); }
  }
  $("#scrim").addEventListener("click", closeDrawer);
  $("#drawer-close").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });
  window.addEventListener("hashchange", route);
  document.body.classList.remove("booting");
  route();
  initConvos();
}
boot();
