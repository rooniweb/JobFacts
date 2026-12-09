"use strict";
// JobFacts web demo. Model output is only ever inserted with textContent.

const $ = (sel) => document.querySelector(sel);
const FIELDS = ["pay", "eligibility", "timezone", "employment_type", "remote", "seniority", "languages", "visa_sponsorship"];
const FIELD_LABEL = {
  pay: "Pay", eligibility: "Eligibility", timezone: "Timezone window", employment_type: "Contract",
  remote: "Remote", seniority: "Seniority", languages: "Languages required", visa_sponsorship: "Visa sponsorship",
};
const ENUM_LABEL = {
  full_time: "Full-time", part_time: "Part-time", contract: "Fixed-term contract", freelance: "Freelance / contractor",
  internship: "Internship", fully_remote: "Fully remote", hybrid: "Hybrid", onsite: "On-site",
  intern: "Intern", junior: "Junior", mid: "Mid-level", senior: "Senior", lead: "Lead",
};
const LANGS = { en: "English", fr: "French", de: "German", es: "Spanish", pt: "Portuguese", it: "Italian", nl: "Dutch" };
const REGIONS = { WORLDWIDE: "Worldwide", EUROPE: "Europe", EU: "EU", EMEA: "EMEA", AFRICA: "Africa",
  NORTH_AMERICA: "North America", LATAM: "Latin America", AMERICAS: "Americas", APAC: "APAC" };
const COUNTRIES = {
  SN: "Senegal", CI: "Côte d'Ivoire", NG: "Nigeria", GH: "Ghana", KE: "Kenya", MA: "Morocco", ZA: "South Africa",
  CM: "Cameroon", FR: "France", BE: "Belgium", CH: "Switzerland", LU: "Luxembourg", DE: "Germany", ES: "Spain",
  PT: "Portugal", NL: "Netherlands", IT: "Italy", IE: "Ireland", PL: "Poland", GB: "United Kingdom",
  US: "United States", CA: "Canada", MX: "Mexico", BR: "Brazil", AR: "Argentina", CO: "Colombia", IN: "India",
  PH: "Philippines", JP: "Japan", SG: "Singapore", AU: "Australia", RU: "Russia", BY: "Belarus", IR: "Iran",
  CU: "Cuba", SY: "Syria",
};
const SYMBOL = { USD: "$", EUR: "€", GBP: "£", CAD: "C$" };

const state = { engines: [], samples: [], gold: null, last: null, tab: "extract" };

// ---------- helpers
function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of [].concat(children)) if (c) node.append(c.nodeType ? c : document.createTextNode(c));
  return node;
}
async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error("request failed"), { status: res.status, body });
  return body;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => (t.hidden = true), 4000);
}
const fmtNum = (n) => Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 });
function money(v, cur) {
  if (v === null || v === undefined) return null;
  return SYMBOL[cur] ? `${SYMBOL[cur]}${fmtNum(v)}` : `${fmtNum(v)} ${cur}`;
}
function range(lo, hi, cur) {
  const a = money(lo, cur), b = money(hi, cur);
  if (a && b) return a === b ? a : `${a} – ${b}`;
  if (a) return `from ${a}`;
  if (b) return `up to ${b}`;
  return null;
}
const utc = (x) => (x === 0 ? "UTC" : `UTC${x > 0 ? "+" : "−"}${Math.abs(x) % 1 ? `${Math.trunc(Math.abs(x))}:30` : Math.abs(x)}`);
const badge = (text, kind = "neutral") => el("span", { class: `badge b-${kind}`, text });
const notStated = () => el("span", { class: "not-stated", text: "Not stated" });

function same(a, b) {
  if (a === b) return true;
  if (a === null || b === null || a === undefined || b === undefined) return (a ?? null) === (b ?? null);
  if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) <= Math.max(0.01, Math.abs(b) * 0.01);
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && [...a].sort().every((x, i) => x === [...b].sort()[i]);
  if (typeof a === "object" && typeof b === "object") {
    const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
    return [...keys].every((k) => same(a[k], b[k]));
  }
  return false;
}

// ---------- rendering of facts
function factValue(field, f) {
  const v = f[field];
  switch (field) {
    case "pay": {
      if (!v) return [notStated()];
      const written = range(v.min, v.max, v.currency);
      const per = v.period ? ` / ${v.period}` : "";
      const out = [el("span", { text: `${written}${per}` })];
      const a = f.pay_annual_usd;
      if (a && (a.min || a.max) && !(v.currency === "USD" && v.period === "year")) {
        out.push(el("span", { class: "muted small", text: `≈ ${range(a.min, a.max, "USD")} / year` }));
      }
      return out;
    }
    case "eligibility": {
      const out = [];
      v.regions.forEach((r) => out.push(badge(REGIONS[r] || r, "ok")));
      v.countries.forEach((c) => out.push(badge(COUNTRIES[c] || c, "ok")));
      v.preferred_countries.forEach((c) => out.push(badge(`★ preferred: ${COUNTRIES[c] || c}`, "info")));
      v.excluded_countries.forEach((c) => out.push(badge(`✕ excluded: ${COUNTRIES[c] || c}`, "danger")));
      return out.length ? out : [notStated()];
    }
    case "timezone":
      if (!v) return [notStated()];
      return [el("span", { text: v.utc_min === v.utc_max ? utc(v.utc_min) : `${utc(v.utc_min)} to ${utc(v.utc_max)}` })];
    case "languages":
      return v.length ? v.map((c) => badge(LANGS[c] || c.toUpperCase())) : [notStated()];
    case "visa_sponsorship":
      if (v === null || v === undefined) return [notStated()];
      return [badge(v ? "Sponsorship offered" : "No sponsorship", v ? "ok" : "warn")];
    default:
      return v ? [el("span", { text: ENUM_LABEL[v] || v })] : [notStated()];
  }
}

function verdictFor(f, code) {
  if (!code) return null;
  const e = f.eligibility;
  if (e.excluded_countries.includes(code)) return "not_eligible";
  if (e.preferred_countries.includes(code)) return "preferred";
  if (f.eligibility_scope === "worldwide") return "eligible";
  if (f.eligibility_scope === "unknown") return "unknown";
  return (f.eligible_countries || []).includes(code) ? "eligible" : "not_eligible";
}
const VERDICT_UI = {
  eligible: ["✓ Eligible", "b-ok"], preferred: ["★ Preferred", "b-info"],
  not_eligible: ["✕ Not eligible", "b-danger"], unknown: ["? Unknown — not stated", "b-warn"],
};
function renderVerdict() {
  const v = $("#verdict"); const code = $("#country").value;
  if (!state.last || !code) { v.textContent = "—"; v.className = "verdict b-neutral"; return; }
  const [text, cls] = VERDICT_UI[verdictFor(state.last.facts, code)];
  v.textContent = text; v.className = `verdict ${cls}`;
}

function renderFacts(container, facts, { gold = null, reportable = false, diff = null } = {}) {
  container.replaceChildren();
  for (const field of FIELDS) {
    const dt = el("dt", {}, [FIELD_LABEL[field]]);
    if (gold) {
      const ok = same(facts[field], gold[field]);
      dt.append(el("span", { class: `gold ${ok ? "hit" : "miss"}`, title: ok ? "matches gold label" : `gold: ${JSON.stringify(gold[field])}`, text: ok ? "✓ gold" : "✗ gold" }));
    }
    if (reportable) dt.append(el("button", { class: "linkish report", text: "Report a mistake", onclick: () => openReport(dd, field, facts[field]) }));
    const dd = el("dd", {}, factValue(field, facts));
    if (gold && !same(facts[field], gold[field])) {
      dd.append(el("div", { class: "gold-expected" }, [el("span", { class: "muted small", text: "expected:" }), ...factValue(field, gold)]));
    }
    const row = el("div", { class: `fact${diff && diff.has(field) ? " diff" : ""}` }, [dt, dd]);
    container.append(row);
  }
}

function openReport(dd, field, predicted) {
  if (dd.querySelector(".report-form")) return;
  const input = el("input", { "aria-label": `Correct value for ${field}`, placeholder: 'Correct value as JSON, e.g. "full_time", null, ["en"]' });
  const form = el("form", { class: "report-form" }, [
    input,
    el("button", { class: "ghost small", type: "submit", text: "Send" }),
    el("button", { class: "ghost small", type: "button", text: "Cancel", onclick: () => form.remove() }),
  ]);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    let correct;
    try { correct = JSON.parse(input.value); } catch { toast("Enter valid JSON (strings in quotes)."); return; }
    try {
      await api("/api/feedback", { method: "POST", body: JSON.stringify({ listing_hash: state.last.listing_hash, field, predicted, correct }) });
      toast("Thanks — correction saved."); form.remove();
    } catch (e) { toast(e.body?.detail ? String(e.body.detail) : "Could not save the correction."); }
  });
  dd.append(form); input.focus();
}

// ---------- extract tab
function updateCounter() {
  const n = $("#listing").value.length;
  $("#counter").textContent = `${n.toLocaleString("en-US")} / 20 000`;
  const help = $("#counter-help");
  const okLen = n >= 50 && n <= 20000;
  help.hidden = n === 0 || okLen;
  help.textContent = n < 50 ? "At least 50 characters." : "At most 20 000 characters.";
  const hasEngine = state.engines.some((e) => e.available);
  $("#extract-btn").disabled = !okLen || !hasEngine;
  $("#compare-btn").disabled = !okLen || !hasEngine;
}

function showError(target, status, body) {
  const d = body?.detail;
  const msg = typeof d === "string" ? d : d?.message || "Unexpected error.";
  const title = status === 503 ? "Engine not configured" : status === 502 ? `Engine failed (${d?.error || "error"})` : status === 422 ? "Invalid input" : "Error";
  target.replaceChildren(el("strong", { text: title }), el("span", { text: msg }));
  if (status === 502 || status === 503) {
    target.append(el("div", {}, [el("button", { class: "linkish", text: "Try another engine", onclick: () => $("#engine").focus() })]));
  }
  target.hidden = false;
}

async function runExtract() {
  const btn = $("#extract-btn"); const text = $("#listing").value;
  btn.disabled = true; btn.replaceChildren(el("span", { class: "spinner" }));
  $("#listing").readOnly = true; $("#result-error").hidden = true;
  try {
    const res = await api("/api/extract", { method: "POST", body: JSON.stringify({ text, engine: $("#engine").value }) });
    state.last = res;
    $("#result-empty").hidden = true; $("#result").hidden = false;
    const meta = [`${res.served_by}`, `${res.latency_ms} ms`];
    if (res.fallback) meta.push("fallback");
    const red = Object.values(res.redactions || {}).reduce((a, b) => a + b, 0);
    if (red) meta.push(`${red} redaction${red > 1 ? "s" : ""}`);
    $("#meta").textContent = meta.join(" · ");
    renderFacts($("#facts"), res.facts, { gold: state.gold, reportable: Boolean(res.listing_hash) });
    $("#raw-json").textContent = JSON.stringify(res, null, 2);
    renderVerdict();
  } catch (e) {
    $("#result").hidden = true; $("#result-empty").hidden = true;
    showError($("#result-error"), e.status, e.body);
  } finally {
    btn.textContent = "Extract"; $("#listing").readOnly = false; updateCounter();
  }
}

// ---------- compare tab
async function runCompare() {
  const chosen = [...document.querySelectorAll("#compare-engines input:checked")].map((i) => i.value);
  const out = $("#compare-out"); out.replaceChildren();
  if (!chosen.length) { toast("Select at least one engine."); return; }
  const btn = $("#compare-btn"); btn.disabled = true; btn.replaceChildren(el("span", { class: "spinner" }));
  try {
    const { results } = await api("/api/compare", { method: "POST", body: JSON.stringify({ text: $("#listing").value, engines: chosen }) });
    const okResults = results.filter((r) => r.facts);
    const diff = new Set(FIELDS.filter((f) => okResults.some((r) => !same(r.facts[f], okResults[0].facts[f]))));
    for (const r of results) {
      const col = el("div", { class: "card compare-col" }, [el("h2", { class: "card-title", text: r.engine })]);
      if (r.facts) {
        const dl = el("dl", { class: "facts" }); renderFacts(dl, r.facts, { gold: state.gold, diff });
        col.append(dl, el("p", { class: "muted small mt", text: `${r.served_by} · ${r.latency_ms} ms${r.fallback ? " · fallback" : ""}` }));
      } else {
        const box = el("div", { class: "error-card" }); showError(box, r.status, { detail: r.error }); col.append(box);
      }
      out.append(col);
    }
  } catch (e) {
    const box = el("div", { class: "error-card" }); showError(box, e.status, e.body); out.append(box);
  } finally { btn.textContent = "Compare"; updateCounter(); }
}

// ---------- evaluation tab
const pct = (x) => (x === null || x === undefined ? "—" : `${(x * 100).toFixed(1)} %`);
async function loadEvaluations() {
  const table = $("#eval-table");
  try {
    const { reports, not_measured } = await api("/api/evaluations");
    const head = el("thead", {}, [el("tr", {}, ["Engine", "Model", "n", "Valid JSON", "Pay", "Eligibility verdict", "All fields", "p50 ms", "$ / 1k"].map((h, i) => el("th", { class: i > 1 ? "num" : "", text: h })))]);
    const body = el("tbody");
    reports.sort((a, b) => b.created_at.localeCompare(a.created_at)).forEach((r) => {
      const m = r.metrics;
      const tr = el("tr", { tabindex: "0", onclick: () => showDetail(r), onkeydown: (ev) => ev.key === "Enter" && showDetail(r) }, [
        el("td", { text: r.engine }), el("td", { text: r.model_id }), el("td", { class: "num", text: String(r.n) }),
        el("td", { class: "num", text: pct(m.valid_json) }), el("td", { class: "num", text: pct(m.field_accuracy.pay) }),
        el("td", { class: "num", text: pct(m.eligibility_verdict_accuracy) }), el("td", { class: "num", text: pct(m.all_correct) }),
        el("td", { class: "num", text: m.latency_ms.p50 ?? "—" }), el("td", { class: "num", text: m.cost_per_1k_usd ?? "—" }),
      ]);
      body.append(tr);
    });
    table.replaceChildren(head, body);
    $("#not-measured").textContent = not_measured.length ? `Not measured yet: ${not_measured.join(", ")}.` : "";
    if (reports.length) showDetail(reports[0]);
  } catch { table.replaceChildren(el("caption", { text: "Could not load evaluation reports." })); }
}
function showDetail(r) {
  const box = $("#eval-detail"); box.hidden = false;
  const bars = Object.entries(r.metrics.field_accuracy).map(([f, v]) => el("div", { class: "bar" }, [
    el("span", { text: FIELD_LABEL[f] || f }), el("div", { class: "bar-track" }, [el("div", { class: "bar-fill", style: `width:${v * 100}%` })]),
    el("span", { class: "num", text: pct(v) }),
  ]));
  const groups = Object.entries(r.groups || {}).map(([g, v]) => el("li", { text: `${g}: ${pct(v.all_correct)} all fields correct (n = ${v.n})` }));
  box.replaceChildren(
    el("h2", { class: "card-title", text: `${r.engine} — per-field accuracy` }), ...bars,
    el("p", { class: "muted small mt", text: `Eligibility F1 ${pct(r.metrics.eligibility_f1)} · annual USD pay ${pct(r.metrics.pay_annual_usd_accuracy)} · dataset ${r.dataset} · commit ${r.git_commit || "n/a"}` }),
    el("ul", { class: "small" }, groups),
  );
}

// ---------- tabs, theme, boot
function setTab(tab) {
  state.tab = tab;
  for (const t of ["extract", "compare", "evaluation"]) {
    $(`#tab-${t}`).setAttribute("aria-selected", String(t === tab));
    $(`#panel-${t}`).hidden = t !== tab;
  }
  if (location.hash !== `#${tab}`) history.replaceState(null, "", `#${tab}`);
  if (tab === "evaluation") loadEvaluations();
}

async function boot() {
  $("#banner").hidden = true;
  try {
    const [engines, samples] = await Promise.all([api("/api/engines"), api("/api/samples")]);
    state.engines = engines; state.samples = samples;
    $("#status-dot").className = "dot ok";
    const sel = $("#engine"); sel.replaceChildren();
    engines.forEach((e) => {
      const o = el("option", { value: e.name, text: e.available ? e.name : `${e.name} (not configured)` });
      if (!e.available) { o.disabled = true; o.title = e.reason; }
      sel.append(o);
    });
    const first = engines.find((e) => e.available); if (first) sel.value = first.name;
    const ce = $("#compare-engines"); ce.replaceChildren();
    engines.forEach((e) => {
      const cb = el("input", { type: "checkbox", value: e.name, id: `cmp-${e.name}` });
      cb.checked = e.available; cb.disabled = !e.available;
      ce.append(el("label", { for: `cmp-${e.name}`, class: "row gap", title: e.reason || "" }, [cb, e.name]));
    });
    const chips = $("#samples"); chips.replaceChildren();
    samples.forEach((s) => chips.append(el("button", { class: "chip", title: s.title, text: `${s.lang.toUpperCase()} · ${s.title}`, onclick: () => {
      $("#listing").value = s.text; state.gold = s.labels; state.last = null;
      $("#result").hidden = true; $("#result-error").hidden = true; $("#result-empty").hidden = false; updateCounter();
    } })));
  } catch {
    $("#status-dot").className = "dot down"; $("#banner").hidden = false;
    $("#extract-btn").disabled = true; $("#compare-btn").disabled = true;
  }
  updateCounter();
}

function init() {
  const country = $("#country");
  country.append(el("option", { value: "", text: "— choose a country —" }));
  Object.entries(COUNTRIES).sort((a, b) => a[1].localeCompare(b[1])).forEach(([c, n]) => country.append(el("option", { value: c, text: n })));
  country.addEventListener("change", renderVerdict);
  $("#listing").addEventListener("input", () => { state.gold = null; updateCounter(); });
  $("#extract-btn").addEventListener("click", runExtract);
  $("#compare-btn").addEventListener("click", runCompare);
  $("#retry").addEventListener("click", boot);
  $("#copy-json").addEventListener("click", () => navigator.clipboard?.writeText($("#raw-json").textContent).then(() => toast("Copied.")));
  document.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter") {
      if (state.tab === "extract" && !$("#extract-btn").disabled) runExtract();
      if (state.tab === "compare" && !$("#compare-btn").disabled) runCompare();
    }
  });
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => setTab(t.dataset.tab));
    t.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") {
        const next = tabs[(i + (ev.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
        next.focus(); setTab(next.dataset.tab);
      }
    });
  });
  const saved = (() => { try { return localStorage.getItem("jobfacts-theme"); } catch { return null; } })();
  if (saved) document.documentElement.dataset.theme = saved;
  $("#theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("jobfacts-theme", next); } catch { /* storage unavailable */ }
  });
  const fromHash = (location.hash || "").slice(1);
  setTab(["extract", "compare", "evaluation"].includes(fromHash) ? fromHash : "extract");
  boot();
}
init();
