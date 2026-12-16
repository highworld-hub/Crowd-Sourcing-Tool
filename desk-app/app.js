/*
 * Kweli Afya desk app (first version).
 *
 * Screens: sign in, dashboard, outbreak alerts, report inbox, one report, fact-checks, story leads, county map.
 * Talks only to the Kweli Afya API (see config.js). No build step, no libraries.
 *
 * Sign-in is interim: each desk user has a personal access code (created with
 * `python -m app.tokens new <name>` on the server). The code is kept in this
 * browser tab only (sessionStorage) and is forgotten when the tab closes.
 * Replace with single sign-on and two-factor sign-in before the team grows.
 */
import { COUNTY_SHAPES } from "./counties.js";

const CFG = Object.assign({ apiBase: "http://localhost:8000", pageSize: 25, refreshSeconds: 60 },
  window.KWELI_DESK_CONFIG || {});
const API = CFG.apiBase.replace(/\/+$/, "");
const TOKEN_KEY = "kweli-desk-token";

/* ---------- Labels ---------- */

const STATUS = {
  new: "New",
  verifying: "Verifying",
  confirmed: "Confirmed",
  not_confirmed: "Couldn't confirm",
  false_alarm: "False alarm",
  sent_to_review: "Sent to fact-check",
  rejected: "Rejected (spam or abuse)"
};
const KIND = { incident: "Something happening", claim: "Claim or rumour" };
const CATEGORY = {
  illness: "Several people sick", water: "Unsafe water or food", deaths: "Unexplained deaths",
  animals: "Sick or dying animals", facility: "Health facility problem", other: "Something else"
};
const CHANNEL = {
  whatsapp: "WhatsApp", facebook: "Facebook", tiktok: "TikTok", x: "X (Twitter)",
  radio: "Radio or TV", community: "In the community", other: "Other"
};
const LINK_PLATFORM = {
  tiktok: "TikTok", facebook: "Facebook", youtube: "YouTube", x: "X (Twitter)", instagram: "Instagram",
  whatsapp: "WhatsApp", telegram: "Telegram", threads: "Threads", other: "a website"
};
const STARTED = { today: "Today", days: "In the last few days", week: "More than a week ago" };
const LANG = { en: "English", sw: "Kiswahili" };
const TOPIC = {
  vaccines: "Vaccines", malaria: "Malaria", cholera: "Cholera", mpox: "Mpox",
  maternal: "Maternal and child health", chronic: "Chronic disease", antibiotics: "Antibiotics and medicines",
  outbreak: "Outbreaks", zoonotic: "Animal-borne disease", other: "Other"
};
const VERDICT = { false: "False", misleading: "Misleading", context: "Missing context", true: "True", unproven: "Unproven" };
const FC_STATUS = { draft: "Draft", in_review: "Waiting for approval", approved: "Approved" };
const HARM = { low: "Low", medium: "Medium", high: "High" };
const HARM_HINT = {
  high: "High harm: people could be hurt if they believe it. Give it priority, and consider asking a health expert.",
  medium: "Medium harm: deal with it soon.",
  low: "Low harm."
};
const DEFAULT_HARM = {
  vaccines: "high", outbreak: "high", chronic: "high", antibiotics: "medium", malaria: "medium",
  cholera: "medium", mpox: "medium", maternal: "medium", zoonotic: "low", other: "low"
};
const HISTORY = {
  "fact_check.created": "started the fact-check",
  "fact_check.edited": "edited",
  "fact_check.report_linked": "linked a report",
  "fact_check.report_unlinked": "unlinked a report",
  "fact_check.submitted": "sent it for approval",
  "fact_check.approval_added": "approved",
  "fact_check.approved": "approved it",
  "fact_check.sent_back": "sent it back to the desk",
  "fact_check.corrected": "added a correction"
};
const GROUP = {
  people: "Illness in people", animals: "Animal illness", water: "Unsafe water or food",
  facility: "Health service problems", other: "Other events"
};
const SEVERITY = { high: "High", medium: "Medium", low: "Low" };
const VERIFICATION = {
  unverified: "Unverified", partly_confirmed: "Partly confirmed", confirmed: "Confirmed", fact_checked: "Fact-checked"
};
const LEAD_STATUS = { draft: "Draft", sent: "Sent to newsroom" };
const LEAD_HISTORY = {
  "lead.created": "started the lead",
  "lead.edited": "edited",
  "lead.material_changed": "changed the source material",
  "lead.template_filled": "filled empty parts from the template",
  "lead.claude_drafted": "drafted empty parts with Claude",
  "lead.copied": "copied the brief",
  "lead.sent": "marked it as sent to the newsroom",
  "lead.reopened": "reopened it"
};
const ALERT_HISTORY = {
  "alert.created": "started the alert",
  "alert.report_added": "added",
  "alert.report_removed": "removed",
  "alert.severity_changed": "changed the severity",
  "alert.county_informed": "recorded that the county team was told",
  "alert.closed": "closed it",
  "alert.reopened": "reopened it"
};
const COUNTIES = Object.keys(COUNTY_SHAPES).sort();

/* ---------- Small helpers ---------- */

const $ = (sel, root = document) => root.querySelector(sel);

/** Build an element. Text is always set as text, never parsed as HTML. */
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : String(c));
  }
  return el;
}

function svg(tag, attrs = {}, ...children) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c) el.append(c instanceof Node ? c : String(c));
  return el;
}

const nairobiTime = new Intl.DateTimeFormat("en-KE", {
  timeZone: "Africa/Nairobi", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit"
});
const fullDate = (iso) => nairobiTime.format(new Date(iso)) + " EAT";

function ago(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  if (s < 86400 * 14) return Math.floor(s / 86400) + " days ago";
  return nairobiTime.format(new Date(iso));
}

const pill = (cls, text) => h("span", { class: "pill " + cls }, text);
const statusPill = (s) => pill("s-" + s, STATUS[s] || s);
const kindPill = (k) => pill(k, KIND[k] || k);
const verdictPill = (v) => (v ? pill("v-" + v, VERDICT[v] || v) : pill("", "No verdict yet"));
const fcStatusPill = (s) => pill("f-" + s, FC_STATUS[s] || s);
const severityPill = (s) => pill("a-" + s, (SEVERITY[s] || s) + " alert");
const verificationPill = (v) => pill("vf-" + v, VERIFICATION[v] || v);
const leadStatusPill = (s) => pill("l-" + s, LEAD_STATUS[s] || s);

/** Start a story lead and open it. body: {alert_ref} or {report_ref} or {} for a blank one. */
async function startLead(body, btn) {
  if (btn) btn.disabled = true;
  try {
    const lead = await api("/v1/desk/leads", { method: "POST", body });
    location.hash = "#/leads/" + encodeURIComponent(lead.ref);
  } catch (e) {
    if (e.status !== 401) toast(e.message, true);
    if (btn) btn.disabled = false;
  }
}

/** A small card listing story leads made from a report or alert, with a button to start one. */
function leadsMiniCard(leads, body, what) {
  const btn = h("button", { class: "btn ghost", type: "button", onclick: () => startLead(body, btn) }, "Start a story lead from this " + what);
  return h("section", { class: "card" }, h("h2", {}, "Story leads"),
    leads.length
      ? h("ul", { class: "minilist" }, leads.map((l) => h("li", {},
        h("div", {}, h("a", { href: "#/leads/" + encodeURIComponent(l.ref) }, l.ref),
          h("div", { class: "muted small" }, l.title || "No headline yet")),
        leadStatusPill(l.status))))
      : h("p", { class: "muted small" }, "A brief for the newsroom, built from this " + what + " and other material."),
    btn);
}

let toastTimer = null;
function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (bad ? " bad" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 3500);
}

/* ---------- Session and API ---------- */

const session = {
  get token() { return sessionStorage.getItem(TOKEN_KEY); },
  set token(v) { v ? sessionStorage.setItem(TOKEN_KEY, v) : sessionStorage.removeItem(TOKEN_KEY); },
  me: null
};

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body, raw = false, token = session.token } = {}) {
  let res;
  try {
    res = await fetch(API + path, {
      method,
      headers: Object.assign(
        { Authorization: "Bearer " + token },
        body ? { "Content-Type": "application/json" } : {}
      ),
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store"
    });
  } catch {
    throw new ApiError(0, "Can't reach the Kweli Afya API at " + API + ". Is it running?");
  }
  if (res.status === 401) {
    if (token === session.token) signOut("Your session ended. Sign in again.");
    throw new ApiError(401, "Sign-in required");
  }
  if (!res.ok) {
    let msg = "Something went wrong (" + res.status + ")";
    try {
      const j = await res.json();
      if (typeof j.detail === "string") msg = j.detail;
      else if (Array.isArray(j.detail) && j.detail[0]?.msg) msg = j.detail[0].msg;
    } catch { /* not JSON */ }
    throw new ApiError(res.status, msg);
  }
  return raw ? res : res.json();
}

function signOut(message) {
  session.token = null;
  session.me = null;
  $("#top").hidden = true;
  location.hash = "#/login";
  if (message) setTimeout(() => toast(message, true), 50);
}

/* ---------- Router ---------- */

let cleanup = [];
function onLeave(fn) { cleanup.push(fn); }

function parseHash() {
  const raw = location.hash.replace(/^#/, "") || "/reports";
  const [path, query = ""] = raw.split("?");
  return { parts: path.split("/").filter(Boolean), params: new URLSearchParams(query) };
}

async function route() {
  cleanup.forEach((fn) => { try { fn(); } catch { /* ignore */ } });
  cleanup = [];
  const { parts, params } = parseHash();
  const view = $("#view");

  if (parts[0] === "login" && params.get("handoff")) return finishMicrosoftSignIn(view, params.get("handoff"));
  if (!session.token) {
    $("#top").hidden = true;
    return renderSignIn(view, params);
  }
  if (!session.me) {
    try {
      session.me = await api("/v1/desk/me");
    } catch (e) {
      if (e.status !== 401) {
        view.replaceChildren(h("div", { class: "empty" }, h("p", { class: "error" }, e.message),
          h("button", { class: "btn", onclick: route }, "Try again")));
      }
      return;
    }
  }
  $("#top").hidden = false;
  $("#who-label").textContent = (session.me.name || session.me.label) + (session.me.is_editor ? " (editor)" : "");
  $("#who-label").title = session.me.label;

  const section = ["map", "factchecks", "alerts", "leads", "dashboard"].includes(parts[0]) ? parts[0] : "reports";
  document.querySelectorAll("[data-nav]").forEach((a) => {
    a.toggleAttribute("aria-current", a.dataset.nav === section);
    if (a.dataset.nav === section) a.setAttribute("aria-current", "page");
  });
  updateAlertCount();

  if (parts[0] === "alerts" && parts[1]) return renderAlert(view, decodeURIComponent(parts[1]));
  if (parts[0] === "alerts") return renderAlerts(view, params);
  if (parts[0] === "dashboard") return renderDashboard(view, params);
  if (parts[0] === "leads" && parts[1]) return renderLead(view, decodeURIComponent(parts[1]));
  if (parts[0] === "leads") return renderLeads(view, params);
  if (parts[0] === "reports" && parts[1]) return renderReport(view, decodeURIComponent(parts[1]));
  if (parts[0] === "map") return renderMap(view, params);
  if (parts[0] === "factchecks" && parts[1] === "new") return renderNewFactCheck(view, params);
  if (parts[0] === "factchecks" && parts[1]) return renderFactCheck(view, decodeURIComponent(parts[1]));
  if (parts[0] === "factchecks") return renderFactChecks(view, params);
  if (parts[0] === "login") { location.hash = "#/reports"; return; }
  return renderInbox(view, params);
}

/* ---------- Sign in ---------- */

const SIGN_IN_ERRORS = {
  cancelled: "Sign-in was cancelled.",
  not_a_member: "Your Microsoft account isn't on the Kweli Afya desk team. Ask an administrator to add your work email.",
  wrong_organisation: "That Microsoft account belongs to another organisation. Use your Willow Health Media work account.",
  microsoft_refused: "Microsoft didn't complete the sign-in, for example because two-step verification wasn't finished. Try again.",
  microsoft_unreachable: "Couldn't reach Microsoft. Try again in a moment.",
  no_email: "Your Microsoft account didn't share an email address. Ask an administrator.",
  bad_token: "The sign-in couldn't be checked. Try again, and tell an administrator if it keeps happening."
};

/** Back from Microsoft with a one-time code: swap it for a desk session, then go to the desk. */
async function finishMicrosoftSignIn(view, code) {
  history.replaceState(null, "", location.pathname + "#/login"); // don't leave the code in the address bar
  view.replaceChildren(h("div", { class: "empty" }, "Signing you in…"));
  try {
    const res = await fetch(API + "/v1/auth/exchange", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }), cache: "no-store"
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || "Sign-in didn't work. Try again.");
    session.token = (await res.json()).token;
    session.me = null;
    location.hash = "#/dashboard";
  } catch (e) {
    $("#top").hidden = true;
    renderSignIn(view, new URLSearchParams(), e.message === "Failed to fetch" ? "Can't reach the Kweli Afya API. Is it running?" : e.message);
  }
}

async function renderSignIn(view, params = new URLSearchParams(), message = "") {
  document.title = "Sign in · Kweli Afya desk";
  let methods = { microsoft: false, access_codes: true };
  try {
    methods = await (await fetch(API + "/v1/auth/config", { cache: "no-store" })).json();
  } catch { /* API unreachable: the code form below still explains */ }
  const problem = message || SIGN_IN_ERRORS[params.get("error")] || (params.get("error") ? "Sign-in didn't work. Try again." : "");

  const msBtn = methods.microsoft
    ? h("a", { class: "btn ms", href: API + "/v1/auth/microsoft/start?return_to=" + encodeURIComponent(location.origin + location.pathname) },
      h("span", { class: "mslogo", "aria-hidden": "true" }, h("i", {}), h("i", {}), h("i", {}), h("i", {})), "Sign in with Microsoft")
    : null;
  const input = h("input", {
    type: "password", id: "code", autocomplete: "current-password", required: true,
    spellcheck: "false", "aria-describedby": "code-help"
  });
  const err = h("p", { class: "error", role: "alert", hidden: !problem }, problem);
  const btn = h("button", { class: methods.microsoft ? "btn ghost" : "btn", type: "submit" }, "Sign in with code");
  const codeForm = methods.access_codes ? h("form", { class: "codeform", novalidate: true },
    h("label", { class: "field", for: "code" }, "Your desk access code", input),
    h("p", { id: "code-help", class: "muted small" },
      "Each person has their own code. Don't share it. You'll stay signed in until you close this tab."),
    btn) : null;
  const form = h("div", { class: "card signincard" },
    h("h1", {}, "Verification desk"),
    h("p", { class: "muted" }, "For Willow Health Media staff only."),
    err,
    msBtn,
    msBtn ? h("p", { class: "muted small" }, "Use your Willow Health Media work account. Microsoft will ask for your second step, such as the Authenticator app.") : null,
    codeForm && msBtn ? h("details", {}, h("summary", {}, "Use an access code instead"), codeForm) : codeForm,
    !msBtn && !codeForm ? h("p", {}, "No sign-in method is set up on this server. Ask an administrator.") : null);

  if (codeForm) codeForm.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const code = input.value.trim();
    if (!code) { err.textContent = "Enter your access code."; err.hidden = false; return; }
    btn.disabled = true; err.hidden = true;
    try {
      session.me = await api("/v1/desk/me", { token: code });
      session.token = code;
      location.hash = "#/reports";
      route();
    } catch (e) {
      err.textContent = e.status === 401 ? "That code wasn't recognised." : e.message;
      err.hidden = false;
      btn.disabled = false;
      input.select();
    }
  });

  view.replaceChildren(h("div", { class: "signin" },
    h("div", { class: "brand" }, $(".brand svg").cloneNode(true),
      h("span", {}, h("b", {}, "Kweli Afya"), h("small", {}, "by Willow Health Media"))),
    form));
  (msBtn || input).focus();
}

/* ---------- Inbox ---------- */

let keepSearchFocus = false; // put the cursor back in the search box after a search redraws the page

function inboxHash(params) {
  const q = new URLSearchParams();
  for (const [k, v] of params) if (v) q.set(k, v);
  const s = q.toString();
  return "#/reports" + (s ? "?" + s : "");
}

async function renderInbox(view, params) {
  document.title = "Reports · Kweli Afya desk";
  const state = {
    status: params.get("status") || "",
    kind: params.get("kind") || "",
    county: params.get("county") || "",
    assigned: params.get("assigned") || "",
    q: params.get("q") || "",
    page: Math.max(1, parseInt(params.get("page") || "1", 10) || 1)
  };
  const go = (changes) => {
    const next = Object.assign({}, state, changes);
    if (!("page" in changes)) next.page = 1;
    location.hash = inboxHash(Object.entries(next).map(([k, v]) => [k, k === "page" && v === 1 ? "" : v]));
  };

  const select = (label, key, options) => h("label", { class: "field" }, label,
    h("select", { onchange: (e) => go({ [key]: e.target.value }) },
      options.map(([v, t]) => h("option", { value: v, selected: state[key] === v }, t))));

  const search = h("input", { type: "search", value: state.q, placeholder: "Reference, place or words in the report" });
  let searchTimer;
  search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { keepSearchFocus = true; go({ q: search.value.trim() }); }, 450);
  });

  const statusChips = h("div", { class: "counts", role: "group", "aria-label": "Filter by status" },
    [["", "All"], ...Object.entries(STATUS)].map(([v, t]) =>
      h("button", { type: "button", class: "chip", "aria-pressed": String(state.status === v), onclick: () => go({ status: v }) }, t)));

  const list = h("div", { class: "list", "aria-live": "polite" }, h("div", { class: "empty" }, "Loading reports…"));
  const pager = h("div", { class: "pager" });
  const newBadge = h("span", { class: "muted small" });

  view.replaceChildren(
    h("div", { class: "pagehead" },
      h("div", {}, h("h1", {}, "Reports"), newBadge),
      h("button", { class: "btn ghost small", type: "button", onclick: () => load(true) }, "Refresh")),
    statusChips,
    h("div", { class: "filters" },
      h("label", { class: "field search" }, "Search", search),
      select("Type", "kind", [["", "All types"], ["incident", KIND.incident], ["claim", KIND.claim]]),
      select("County", "county", [["", "All counties"], ...COUNTIES.map((c) => [c, c])]),
      select("Assigned", "assigned", [["", "Anyone"], [session.me.label, "Me"], ["none", "Unassigned"],
        ...session.me.team.filter((t) => t !== session.me.label).map((t) => [t, t])])),
    list, pager);
  if (keepSearchFocus) {
    keepSearchFocus = false;
    search.focus();
    search.setSelectionRange(search.value.length, search.value.length);
  }

  async function load(manual = false) {
    const q = new URLSearchParams({ limit: CFG.pageSize, offset: (state.page - 1) * CFG.pageSize });
    for (const k of ["status", "kind", "county", "assigned", "q"]) if (state[k]) q.set(k, state[k]);
    try {
      const res = await api("/v1/desk/reports?" + q, { raw: true });
      const rows = await res.json();
      const total = parseInt(res.headers.get("X-Total-Count") || String(rows.length), 10);
      drawRows(rows, total);
      api("/v1/desk/reports?status=new&limit=1", { raw: true })
        .then((r) => { const n = r.headers.get("X-Total-Count"); newBadge.textContent = n ? n + " new waiting" : ""; })
        .catch(() => {});
      if (manual) toast("Up to date");
    } catch (e) {
      if (e.status !== 401) list.replaceChildren(h("div", { class: "empty" }, h("p", { class: "error" }, e.message)));
    }
  }

  function drawRows(rows, total) {
    if (!rows.length) {
      const filtered = state.status || state.kind || state.county || state.assigned || state.q;
      list.replaceChildren(h("div", { class: "empty" },
        filtered ? "No reports match these filters." : "No reports yet. New reports from the public form appear here."));
      pager.replaceChildren();
      return;
    }
    list.replaceChildren(...rows.map((r) => h("a", { class: "row k-" + r.kind, href: "#/reports/" + encodeURIComponent(r.ref) },
      h("div", {}, h("div", { class: "ref" }, r.ref), h("div", { class: "when", title: fullDate(r.created_at) }, ago(r.created_at))),
      h("div", { class: "what" },
        h("div", { class: "where" }, r.county, r.place ? " · " + r.place : "",
          r.kind === "incident" && r.category ? " · " + (CATEGORY[r.category] || r.category) : "",
          r.kind === "claim" && r.channel ? " · via " + (CHANNEL[r.channel] || r.channel) : "",
          r.link_platform ? " · link to " + (LINK_PLATFORM[r.link_platform] || "a website") : ""),
        h("div", { class: "text" }, r.text_preview)),
      h("div", { class: "side" },
        h("div", {}, kindPill(r.kind), " ", statusPill(r.status)),
        h("div", {}, [r.photos ? r.photos + (r.photos === 1 ? " photo" : " photos") : "", r.video_count ? (r.video_count === 1 ? "1 recording" : r.video_count + " recordings") : "",
          r.has_contact ? "contact given" : "", r.affected ? r.affected + " affected" : ""].filter(Boolean).join(" · ")),
        h("div", {}, r.assigned_to ? "Assigned: " + r.assigned_to : "Unassigned")))));

    const pages = Math.max(1, Math.ceil(total / CFG.pageSize));
    const from = (state.page - 1) * CFG.pageSize + 1;
    pager.replaceChildren(
      h("span", {}, `Showing ${from}–${from + rows.length - 1} of ${total}`),
      h("span", {},
        h("button", { class: "btn ghost small", type: "button", disabled: state.page <= 1, onclick: () => go({ page: state.page - 1 }) }, "Previous"),
        " ",
        h("button", { class: "btn ghost small", type: "button", disabled: state.page >= pages, onclick: () => go({ page: state.page + 1 }) }, "Next")));
  }

  await load();
  const timer = setInterval(() => {
    if (document.visibilityState === "visible" && document.activeElement !== search) load();
  }, CFG.refreshSeconds * 1000);
  onLeave(() => clearInterval(timer));
}

/* ---------- Outbreak alerts ---------- */

/** Number of active alerts, shown next to the Alerts tab. High alerts make it red. */
async function updateAlertCount() {
  const badge = $("#alert-count");
  try {
    const [all, high] = await Promise.all([
      api("/v1/desk/alerts?limit=1", { raw: true }),
      api("/v1/desk/alerts?limit=1&severity=high", { raw: true })
    ]);
    const n = parseInt(all.headers.get("X-Total-Count") || "0", 10);
    const nHigh = parseInt(high.headers.get("X-Total-Count") || "0", 10);
    badge.textContent = String(n);
    badge.hidden = !n;
    badge.classList.toggle("hot", nHigh > 0);
    badge.title = n + " active alert" + (n === 1 ? "" : "s") + (nHigh ? ", " + nHigh + " high" : "");
  } catch { badge.hidden = true; }
}

function span(a) {
  const first = new Date(a.first_report_at), last = new Date(a.last_report_at);
  const hours = Math.max(0, (last - first) / 3600000);
  const length = hours < 1 ? "within an hour" : hours < 48 ? "over " + Math.round(hours) + " hours" : "over " + Math.round(hours / 24) + " days";
  return a.reports_total > 1 ? "Reports " + length : "";
}

function alertTitle(a) {
  return (GROUP[a.group] || a.group) + " in " + a.county;
}

function alertFigures(a) {
  return [
    a.reports + (a.reports === 1 ? " report" : " reports") + (a.reports_total > a.reports ? " (" + (a.reports_total - a.reports) + " not counted)" : ""),
    a.deaths ? a.deaths + " of deaths" : "",
    a.affected ? a.affected + " affected (as reported)" : "",
    a.confirmed ? a.confirmed + " confirmed" : ""
  ].filter(Boolean).join(" · ");
}

async function renderAlerts(view, params) {
  document.title = "Alerts · Kweli Afya desk";
  const state = { status: params.get("status") || "active", county: params.get("county") || "" };
  const go = (changes) => {
    const q = new URLSearchParams(Object.assign({}, state, changes));
    for (const [k, v] of [...q]) if (!v || (k === "status" && v === "active")) q.delete(k);
    location.hash = "#/alerts" + (q.toString() ? "?" + q : "");
  };
  const list = h("div", { class: "alerts", "aria-live": "polite" }, h("div", { class: "empty" }, "Loading alerts…"));

  view.replaceChildren(
    h("div", { class: "pagehead" },
      h("div", {}, h("h1", {}, "Outbreak alerts"),
        h("p", { class: "muted small" }, "Incident reports of the same kind from one county within 72 hours are grouped here automatically.")),
      h("button", { class: "btn ghost small", type: "button", onclick: () => load(true) }, "Refresh")),
    h("div", { class: "filters" },
      h("div", { class: "counts", role: "group", "aria-label": "Show alerts" },
        [["active", "Active"], ["closed", "Closed"], ["all", "All"]].map(([v, t]) =>
          h("button", { type: "button", class: "chip", "aria-pressed": String(state.status === v), onclick: () => go({ status: v }) }, t))),
      h("label", { class: "field" }, "County",
        h("select", { onchange: (e) => go({ county: e.target.value }) },
          [["", "All counties"], ...COUNTIES.map((c) => [c, c])].map(([v, t]) => h("option", { value: v, selected: state.county === v }, t))))),
    list,
    h("details", { class: "card rules" }, h("summary", {}, "How alerts are rated"),
      h("ul", {},
        h("li", {}, h("b", {}, "High: "), "4 or more reports, or 2 or more reports of deaths."),
        h("li", {}, h("b", {}, "Medium: "), "3 reports, 2 reports of sick animals, any report of deaths, or any report the desk confirmed."),
        h("li", {}, h("b", {}, "Low: "), "2 reports.")),
      h("p", { class: "muted small" }, "Reports marked false alarm or rejected don't count. A single report of deaths starts an alert on its own. " +
        "Illness and deaths count as one kind. Alerts stay active until someone closes them.")));

  async function load(manual = false) {
    const q = new URLSearchParams({ status: state.status, limit: 100 });
    if (state.county) q.set("county", state.county);
    try {
      const rows = await api("/v1/desk/alerts?" + q);
      list.replaceChildren(...(rows.length ? rows.map(alertCard) : [h("div", { class: "empty" },
        state.status === "active" ? "No active alerts. When reports start to cluster, they'll show up here." : "No alerts here.")]));
      if (manual) { toast("Up to date"); updateAlertCount(); }
    } catch (e) {
      if (e.status !== 401) list.replaceChildren(h("div", { class: "empty" }, h("p", { class: "error" }, e.message)));
    }
  }

  function alertCard(a) {
    return h("a", { class: "alertcard sev-" + a.severity + (a.status === "closed" ? " closed" : ""), href: "#/alerts/" + encodeURIComponent(a.ref) },
      h("div", { class: "ahead" },
        h("div", {}, h("b", {}, alertTitle(a)), h("div", { class: "muted small" }, a.ref + " · started " + ago(a.created_at))),
        h("div", {}, a.status === "closed" ? pill("", "Closed") : severityPill(a.severity))),
      h("div", {}, alertFigures(a)),
      a.places.length ? h("div", { class: "muted small" }, "Places: " + a.places.join(", ")) : null,
      h("div", { class: "muted small" }, [span(a), "latest " + ago(a.last_report_at)].filter(Boolean).join(" · ")),
      h("div", { class: "flags" },
        a.county_informed_at
          ? pill("informed", "County team told " + ago(a.county_informed_at))
          : a.status === "active" ? pill("not-informed", "County team not told yet") : null,
        a.quiet && a.status === "active" ? pill("", "No new reports for 3 days") : null));
  }

  await load();
  const timer = setInterval(() => { if (document.visibilityState === "visible") load(); }, CFG.refreshSeconds * 1000);
  onLeave(() => clearInterval(timer));
}

async function renderAlert(view, ref) {
  document.title = ref + " · Kweli Afya desk";
  const path = "/v1/desk/alerts/" + encodeURIComponent(ref);
  view.replaceChildren(h("div", { class: "empty" }, "Loading " + ref + "…"));
  let a;
  try {
    a = await api(path);
  } catch (e) {
    if (e.status !== 401) {
      view.replaceChildren(h("a", { class: "back", href: "#/alerts" }, "← All alerts"),
        h("div", { class: "empty" }, h("p", { class: "error" }, e.status === 404 ? "No alert with reference " + ref + "." : e.message)));
    }
    return;
  }
  draw(a);

  async function act(fn, done) {
    try {
      draw(await fn());
      toast(done);
      updateAlertCount();
      return true;
    } catch (e) {
      if (e.status !== 401) toast(e.message, true);
      return false;
    }
  }

  function draw(a) {
    const fact = (label, value) => value ? h("div", {}, h("dt", {}, label), h("dd", {}, value)) : null;
    const main = h("div", { class: "main" },
      h("section", { class: "card sevcard sev-" + a.severity },
        h("div", { class: "pagehead" },
          h("div", {}, h("h1", {}, alertTitle(a)), h("div", { class: "muted small" }, a.ref)),
          h("div", {}, a.status === "closed" ? pill("", "Closed") : severityPill(a.severity))),
        h("p", { class: "big" }, alertFigures(a)),
        h("dl", { class: "facts" },
          fact("First report", fullDate(a.first_report_at)),
          fact("Latest report", fullDate(a.last_report_at) + (a.quiet && a.status === "active" ? " (no new reports for 3 days)" : "")),
          fact("Places", a.places.join(", ")),
          fact("Alert started", fullDate(a.created_at))),
        h("p", { class: "muted small" }, "These are reports from the public. Check them before treating this as an outbreak.")),
      reportsCard(a));
    view.replaceChildren(
      h("a", { class: "back", href: "#/alerts" }, "← All alerts"),
      h("div", { class: "detail" }, main, h("aside", { class: "side" }, countyCard(a),
        leadsMiniCard(a.story_leads || [], { alert_ref: a.ref }, "alert"), closeCard(a), historyCard(a))));
  }

  function reportsCard(a) {
    const input = h("input", { type: "text", placeholder: "Report reference, e.g. IN-261214-ZYVU", "aria-label": "Report reference to add" });
    const form = h("form", { class: "linkform" }, input, h("button", { class: "btn small", type: "submit" }, "Add"));
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const r = input.value.trim();
      if (r) act(() => api(path + "/reports", { method: "POST", body: { report_ref: r } }), "Report added");
    });
    return h("section", { class: "card" },
      h("h2", {}, "Reports in this alert"),
      h("p", { class: "muted small" }, "Open each report to check it. Marking a report confirmed or a false alarm updates the alert's rating."),
      a.linked_reports.length
        ? h("div", { class: "list" }, a.linked_reports.map((r) => h("div", { class: "row k-incident" },
          h("div", {}, h("a", { class: "ref", href: "#/reports/" + encodeURIComponent(r.ref) }, r.ref),
            h("div", { class: "when", title: fullDate(r.created_at) }, ago(r.created_at))),
          h("div", { class: "what" },
            h("div", { class: "where" }, [r.place, CATEGORY[r.category] || r.category, r.affected ? r.affected + " affected" : ""].filter(Boolean).join(" · ")),
            h("div", { class: "text" }, r.text_preview)),
          h("div", { class: "side" }, h("div", {}, statusPill(r.status)),
            h("button", { class: "btn ghost small", type: "button", "aria-label": "Remove " + r.ref + " from this alert",
              onclick: () => { if (confirm("Remove " + r.ref + " from this alert? Do this only if it was grouped by mistake.")) act(() => api(path + "/reports/" + encodeURIComponent(r.ref), { method: "DELETE" }), "Report removed"); } },
            "Remove")))))
        : h("p", { class: "muted" }, "No reports in this alert."),
      h("details", {}, h("summary", {}, "Add a report the grouping missed"),
        h("p", { class: "muted small" }, "Any incident report from " + a.county + " that isn't in another alert."), form));
  }

  function countyCard(a) {
    const note = h("textarea", { id: "inf-note", maxlength: "2000", placeholder: "Who you told, how, and what they said. E.g. Called the county disease surveillance coordinator; they're sending a team." });
    const save = h("button", { class: "btn", type: "button" }, a.county_informed_at ? "Record another contact" : "Record that we told them");
    save.addEventListener("click", () => {
      if (!note.value.trim()) { toast("Write who you told and how", true); note.focus(); return; }
      save.disabled = true;
      act(() => api(path + "/informed", { method: "POST", body: { note: note.value.trim() } }), "Recorded")
        .then((ok) => { if (!ok) save.disabled = false; });
    });
    return h("section", { class: "card stackform" }, h("h2", {}, a.county + " county health team"),
      a.county_informed_at
        ? h("div", { class: "note-box good" }, h("b", {}, "Told " + fullDate(a.county_informed_at) + " by " + a.county_informed_by),
          a.county_informed_note ? h("div", {}, a.county_informed_note) : null)
        : h("p", { class: "note-box" }, "Not told yet. For high alerts, or any report of deaths, contact the county disease surveillance coordinator as soon as you've done a first check."),
      h("label", { class: "field", for: "inf-note" }, a.county_informed_at ? "Add a later contact" : "Record the contact", note),
      h("div", { class: "btnrow" }, save));
  }

  function closeCard(a) {
    if (a.status === "closed") {
      const reopen = h("button", { class: "btn ghost", type: "button",
        onclick: () => act(() => api(path + "/reopen", { method: "POST" }), "Alert reopened") }, "Reopen");
      return h("section", { class: "card" }, h("h2", {}, "Closed"),
        h("p", {}, "Closed " + fullDate(a.closed_at) + " by " + a.closed_by + (a.close_note ? ": " : ""), a.close_note || ""),
        h("p", { class: "muted small" }, "New reports from this county start a new alert."),
        h("div", { class: "btnrow" }, reopen));
    }
    const note = h("textarea", { id: "close-note", maxlength: "2000", placeholder: "Why: e.g. county team investigated, false alarm, outbreak over" });
    const btn = h("button", { class: "btn ghost", type: "button" }, "Close alert");
    btn.addEventListener("click", () => {
      if (!note.value.trim()) { toast("Say why you're closing it", true); note.focus(); return; }
      btn.disabled = true;
      act(() => api(path + "/close", { method: "POST", body: { note: note.value.trim() } }), "Alert closed")
        .then((ok) => { if (!ok) btn.disabled = false; });
    });
    return h("section", { class: "card stackform" }, h("h2", {}, "Close this alert"),
      h("p", { class: "muted small" }, "When it's been dealt with, or the reports turned out to be unrelated."),
      h("label", { class: "field", for: "close-note" }, "Reason", note),
      h("div", { class: "btnrow" }, btn));
  }

  function historyCard(a) {
    return h("section", { class: "card" }, h("h2", {}, "History"),
      h("ul", { class: "notes" }, a.history.map((e) => h("li", {},
        h("div", { class: "meta" }, fullDate(e.at)),
        h("div", { class: "body" }, (e.actor === "system" ? "Automatic grouping " : e.actor + " ") + (ALERT_HISTORY[e.action] || e.action) +
          (e.details.report ? " " + e.details.report : "") +
          (e.details.old && e.details.new ? " from " + e.details.old + " to " + e.details.new : "") +
          (e.action === "alert.created" && e.details.severity ? " (" + e.details.severity + ")" : "") +
          (e.details.note ? ": “" + e.details.note + "”" : ""))))));
  }
}

/* ---------- One report ---------- */

async function renderReport(view, ref) {
  document.title = ref + " · Kweli Afya desk";
  const objectUrls = [];
  onLeave(() => objectUrls.forEach((u) => URL.revokeObjectURL(u)));
  view.replaceChildren(h("div", { class: "empty" }, "Loading " + ref + "…"));

  let r;
  try {
    r = await api("/v1/desk/reports/" + encodeURIComponent(ref));
  } catch (e) {
    if (e.status !== 401) {
      view.replaceChildren(h("a", { class: "back", href: "#/reports" }, "← All reports"),
        h("div", { class: "empty" }, h("p", { class: "error" }, e.status === 404 ? "No report with reference " + ref + "." : e.message)));
    }
    return;
  }
  draw(r);

  function draw(r) {
    const fact = (label, value) => value ? h("div", {}, h("dt", {}, label), h("dd", {}, value)) : null;
    const facts = h("dl", { class: "facts" },
      fact("Type", KIND[r.kind]),
      fact("Received", fullDate(r.created_at)),
      fact("County", r.county),
      fact("Place", r.place),
      r.kind === "incident" ? fact("What it is", CATEGORY[r.category] || r.category) : fact("Seen on", CHANNEL[r.channel] || r.channel),
      fact("Started", STARTED[r.started] || r.started),
      fact("People or animals affected", r.affected ? String(r.affected) : null),
      fact("Language", LANG[r.lang] || r.lang),
      fact("Sent from", r.embedded_on || (r.source === "web" ? "Web form" : r.source)));

    const photos = r.attachments.length
      ? h("div", { class: "photos" }, r.attachments.map((a) => photoTile(a)))
      : h("p", { class: "muted" }, "No photos with this report.");

    const main = h("div", { class: "main" },
      h("section", { class: "card" },
        h("div", { class: "pagehead" },
          h("h1", {}, r.ref),
          h("div", {}, kindPill(r.kind), " ", statusPill(r.status))),
        facts),
      h("section", { class: "card" }, h("h2", {}, "What they reported"), h("p", { class: "reporttext" }, r.text)),
      r.link ? linkCard(r) : null,
      h("section", { class: "card" }, h("h2", {}, "Photos"),
        h("p", { class: "muted small" }, "The photos shown carry no location or camera data. What the original held is summarised under each photo; the full details, GPS included, open only on request and are logged. Viewing photos is logged too." +
          (session.me.claude ? " Read with Claude sends the photo and the report text (never contact details) to Anthropic." : "")),
        photos),
      (r.videos || []).some((v) => v.kind !== "audio") ? h("section", { class: "card" }, h("h2", {}, "Video from the scene"),
        h("p", { class: "muted small" }, "The video shown has no location or camera data. Keyframes below get the same checks as photos. Watching is logged."),
        r.videos.filter((v) => v.kind !== "audio").map((v) => videoBlock(v))) : null,
      (r.videos || []).some((v) => v.kind === "audio") ? h("section", { class: "card" }, h("h2", {}, "Voice note"),
        h("p", { class: "muted small" }, "What the reporter said, with an automatic transcript. Listening is logged."),
        r.videos.filter((v) => v.kind === "audio").map((v) => videoBlock(v))) : null);

    view.replaceChildren(
      h("a", { class: "back", href: "#/reports" }, "← All reports"),
      h("div", { class: "detail" }, main, h("aside", { class: "side" }, alertCard(r), workCard(r), factCheckCard(r),
        leadsMiniCard(r.story_leads || [], { report_ref: r.ref }, "report"), contactCard(r), notesCard(r))));
  }

  function alertCard(r) {
    if (!r.alert) return null;
    const a = r.alert;
    return h("a", { class: "card alertlink sev-" + a.severity, href: "#/alerts/" + encodeURIComponent(a.ref) },
      h("div", {}, h("b", {}, "Part of alert " + a.ref),
        h("div", { class: "muted small" }, (GROUP[a.group] || a.group) + " in " + r.county + (a.status === "closed" ? " · closed" : ""))),
      a.status === "closed" ? pill("", "Closed") : severityPill(a.severity));
  }

  function factCheckCard(r) {
    const linked = r.fact_checks || [];
    const results = h("ul", { class: "minilist" });
    const search = h("input", { type: "search", placeholder: "Search fact-checks", "aria-label": "Search fact-checks to link" });
    let t;
    search.addEventListener("input", () => {
      clearTimeout(t);
      t = setTimeout(async () => {
        const q = search.value.trim();
        if (q.length < 2) { results.replaceChildren(); return; }
        try {
          const rows = await api("/v1/desk/factchecks?limit=6&q=" + encodeURIComponent(q));
          const fresh = rows.filter((f) => !linked.some((l) => l.ref === f.ref));
          results.replaceChildren(...(fresh.length ? fresh.map((f) => h("li", {},
            h("div", {}, h("b", {}, f.ref), h("div", { class: "muted small" }, f.headline_en || f.claim)),
            h("button", { class: "btn small", type: "button", onclick: async () => {
              try {
                await api("/v1/desk/factchecks/" + encodeURIComponent(f.ref) + "/links", { method: "POST", body: { report_ref: r.ref } });
                toast("Linked to " + f.ref);
                draw(await api("/v1/desk/reports/" + encodeURIComponent(r.ref)));
              } catch (e) { if (e.status !== 401) toast(e.message, true); }
            } }, "Link"))) : [h("li", { class: "muted small" }, "No matching fact-checks.")]));
        } catch (e) { if (e.status !== 401) toast(e.message, true); }
      }, 350);
    });
    return h("section", { class: "card" },
      h("h2", {}, "Fact-check"),
      linked.length
        ? h("ul", { class: "minilist" }, linked.map((f) => h("li", {},
          h("div", {}, h("a", { href: "#/factchecks/" + encodeURIComponent(f.ref) }, f.ref),
            h("div", { class: "muted small" }, f.headline_en || f.claim)),
          h("div", {}, verdictPill(f.verdict), " ", fcStatusPill(f.status)))))
        : h("p", { class: "muted" }, r.kind === "claim" ? "Not fact-checked yet." : "Usually for claims. Incidents are verified on the ground."),
      h("a", { class: "btn ghost", href: "#/factchecks/new?report=" + encodeURIComponent(r.ref) }, "Start a fact-check from this report"),
      h("details", {}, h("summary", {}, "Link to an existing fact-check"), search, results));
  }

  /** Claims: the post or video the reporter pasted, and other reports of the same post. */
  function linkCard(r) {
    let site = "";
    try { site = new URL(r.link).hostname.replace(/^www\./, ""); } catch { /* shown as text below */ }
    const platform = LINK_PLATFORM[r.link_platform] || "a website";
    const n = r.same_link.length;
    return h("section", { class: "card linkcard" },
      h("div", { class: "rhead" }, h("h2", {}, "Where they saw it"), pill("", r.link_platform === "other" ? site : platform)),
      h("p", { class: "linktext" }, r.link),
      h("div", { class: "btnrow" },
        h("a", { class: "btn ghost", href: r.link, target: "_blank", rel: "noopener noreferrer nofollow" }, "Open the post on " + (r.link_platform === "other" ? site : platform))),
      h("p", { class: "muted small" }, "Opens on the platform's own site. From a desk computer, don't sign in, comment, react or download anything. " +
        "If the post may be deleted, take a screenshot and add it to the notes."),
      n ? h("div", { class: "note-box" }, h("b", {}, n === 1 ? "1 other report points to this post: " : n + " other reports point to this post: "),
        r.same_link.map((ref, i) => [i ? ", " : "", h("a", { href: "#/reports/" + encodeURIComponent(ref) }, ref)]),
        ". Link them to the same fact-check.") : null);
  }

  /** What is said in a video or voice note: the automatic transcript, with timings. */
  function transcriptBox(v) {
    const LANGS = { en: "English", sw: "Kiswahili" };
    if (v.transcript_status === "pending") {
      return h("p", { class: "muted small" }, "Writing down what's said… Refresh in a minute.");
    }
    if (v.transcript_status === "failed") {
      return h("p", { class: "muted small" }, "What's said couldn't be written down automatically. Listen to it instead.");
    }
    if (v.transcript_status !== "done" || !v.transcript) return null;
    const tr = v.transcript;
    const at = (s) => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
    return h("div", { class: "transcript" },
      h("div", { class: "rhead" }, h("b", {}, "What is said"), pill("", LANGS[tr.language] || tr.language)),
      tr.text ? h("blockquote", {}, tr.text) : h("p", { class: "muted" }, "No speech was heard."),
      tr.segments && tr.segments.length > 1 ? h("details", {}, h("summary", {}, "With timings"),
        h("ul", { class: "segments" }, tr.segments.map((s) => h("li", {}, h("span", { class: "muted small" }, at(s.start) + " "), s.text)))) : null,
      h("p", { class: "muted small" }, "Automatic transcript (" + tr.model + "), made on our own server. It can mishear names, places and " +
        "Kiswahili words: listen before quoting it."));
  }

  /** One video: player, how live it is, where it was filmed, metadata findings, keyframes with photo checks. */
  function videoBlock(v) {
    const audio = v.kind === "audio", noun = audio ? "voice note" : "video", doing = audio ? "recording" : "filming";
    const SOURCE = audio
      ? { recorded: "Recorded in the form", upload: "Uploaded from the phone", camera_app: "Recorded with the phone" }
      : { recorded: "Recorded in the form", camera_app: "Filmed with the phone's camera app", upload: "Uploaded from the phone" };
    const fr = v.freshness || {};
    const mins = (s) => s < 90 ? s + " seconds" : Math.round(s / 60) + " minutes";
    const findings = [];
    if (v.source === "recorded" && fr.sent_after_s !== undefined) {
      findings.push([fr.live ? "good" : "info", (fr.live ? "Live: " : "") + "sent " + mins(fr.sent_after_s) + " after " + doing + " ended."]);
    } else if (v.source === "recorded") {
      findings.push(["info", "Recorded in the form; the send time couldn't be checked."]);
    } else {
      findings.push(["info", "Not recorded in the form, so how recent it is depends on the file's own data below."]);
    }
    const lc = v.location_check;
    if (lc) {
      const acc = lc.accuracy_m ? " (within about " + lc.accuracy_m + " m)" : "";
      if (lc.status === "matches") findings.push(["good", "Phone was in " + lc.county + " while filming, as reported" + acc + "."]);
      else if (lc.status === "near_border") findings.push(["info", "Phone was just outside the reported county (" + lc.km_from_reported + " km)" + acc + "."]);
      else if (lc.status === "other_county") findings.push(["warn", "Phone was in " + lc.county + ", not the reported county, while filming" + acc + "."]);
      else findings.push(["warn", "Phone was outside Kenya while filming" + acc + "."]);
    } else if (v.source === "recorded" && !audio) {
      findings.push(["info", "The reporter didn't share their location."]);
    }
    for (const f of ((v.metadata || {}).findings || [])) findings.push([f.level, f.text]);

    const LEVEL = { good: "✓", warn: "!", info: "i" };
    const status = {
      awaiting_upload: "The " + noun + " hasn't arrived yet. The reporter's upload may have failed or still be on its way.",
      processing: "The " + noun + " arrived and is being processed. Refresh in a moment.",
      failed: "The " + noun + " couldn't be processed" + (v.error ? ": " + v.error : ".")
    }[v.status];

    const player = h("div", { class: "vplayer" });
    if (v.status === "ready") {
      const btn = h("button", { class: "btn ghost", type: "button" }, "Play " + noun + " (logged)");
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const blob = await (await api(v.url, { raw: true })).blob();
          const u = URL.createObjectURL(blob);
          objectUrls.push(u);
          const video = h(audio ? "audio" : "video", { controls: true, playsinline: true, preload: "metadata", src: u });
          player.replaceChildren(video);
          video.play().catch(() => {});
        } catch (e) {
          if (e.status !== 401) toast(e.message, true);
          btn.disabled = false;
        }
      });
      player.append(btn);
    }

    const details = h("div", {});
    if (v.has_location || v.has_full_metadata) {
      const b = h("button", { class: "linkbtn", type: "button" }, "Show " + [v.has_location && "exact location", v.has_full_metadata && "all metadata"].filter(Boolean).join(" and ") + " (logged)");
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const d = await api("/v1/desk/videos/" + encodeURIComponent(v.id) + "/details");
          const loc = d.location;
          const tags = Object.entries(d.exiftool || {}).sort(([x], [y]) => x.localeCompare(y));
          b.replaceWith(h("div", { class: "fullmeta" },
            loc ? h("p", {}, h("b", {}, "Location while filming: "), loc.lat.toFixed(5) + ", " + loc.lon.toFixed(5) + " ",
              h("a", { href: `https://www.openstreetmap.org/?mlat=${loc.lat}&mlon=${loc.lon}#map=16/${loc.lat}/${loc.lon}`, target: "_blank", rel: "noopener noreferrer" }, "Open map"),
              h("span", { class: "muted small" }, " Private: this can point to where the reporter is.")) : null,
            tags.length ? h("details", {}, h("summary", {}, tags.length + " metadata fields"),
              h("table", { class: "metatable" }, h("tbody", {}, tags.map(([k, val]) => h("tr", {}, h("th", {}, k), h("td", {}, typeof val === "object" ? JSON.stringify(val) : String(val))))))) : null,
            h("p", { class: "muted small" }, "Your viewing was logged.")));
        } catch (e) {
          if (e.status !== 401) toast(e.message, true);
          b.disabled = false;
        }
      });
      details.append(b);
    }

    const facts = [SOURCE[v.source] || v.source,
      v.duration_ms ? Math.round(v.duration_ms / 1000) + " s" : "",
      v.width ? v.width + "×" + v.height : "",
      v.size_bytes ? (v.size_bytes < 1048576 ? Math.max(1, Math.round(v.size_bytes / 1024)) + " KB" : (v.size_bytes / 1048576).toFixed(1) + " MB") : "",
      v.received_at ? "received " + ago(v.received_at) : ""].filter(Boolean).join(" · ");
    return h("div", { class: "vblock" },
      h("div", { class: "rhead" }, h("b", {}, facts),
        v.source === "recorded" && fr.live ? pill("m-good", "Live") : v.source === "recorded" ? pill("m-unclear", "Recorded in form") : pill("m-unclear", "Not recorded live")),
      status ? h("p", { class: v.status === "failed" ? "error" : "note-box" }, status) : null,
      player,
      h("ul", { class: "findings" }, findings.map(([level, text]) => h("li", { class: "f-" + level },
        h("span", { class: "fi", "aria-hidden": "true" }, LEVEL[level] || "i"),
        h("span", { class: "sr-only" }, level === "warn" ? "Check: " : level === "good" ? "OK: " : "Note: "), text))),
      details,
      transcriptBox(v),
      v.keyframes.length ? h("details", { class: "frames", open: true },
        h("summary", {}, v.keyframes.length + " keyframes: check them like photos (seen before, web search, Claude)"),
        h("div", { class: "photos" }, v.keyframes.map((a) => {
          const tile = photoTile(a);
          tile.prepend(h("b", { class: "small" }, "At " + Math.round((a.frame_ms || 0) / 1000) + " s"));
          return tile;
        }))) : null);
  }

  function photoTile(a) {
    const img = h("img", { alt: "Photo " + (a.position + 1) + " sent with this report" });
    const btn = h("button", { type: "button", "aria-label": "Open photo " + (a.position + 1) + " larger", onclick: () => openViewer(img.src) }, img);
    api(a.url, { raw: true })
      .then((res) => res.blob())
      .then((b) => { const u = URL.createObjectURL(b); objectUrls.push(u); img.src = u; })
      .catch(() => { btn.replaceChildren(h("span", { class: "muted small" }, "Photo couldn't load")); });
    return h("div", { class: "photo" }, btn,
      h("span", {}, `${a.width}×${a.height} · ${Math.round(a.size_bytes / 1024)} KB` +
        (a.file_date ? " · file saved " + nairobiTime.format(new Date(a.file_date)) : "")),
      a.seen_before.length
        ? h("div", { class: "seen" }, "Same picture seen in: ",
          a.seen_before.map((ref, i) => [i ? ", " : "", h("a", { href: "#/reports/" + encodeURIComponent(ref) }, ref)]))
        : null,
      metaBox(a),
      webBox(a),
      aiBox(a),
      readingBox(a));
  }

  /** Hive's AI-generated image check: one signal, never a verdict. */
  function aiBox(a) {
    const box = h("div", { class: "websearch" });
    const run = async (again) => {
      box.replaceChildren(h("p", { class: "muted small", role: "status" }, "Checking whether the picture looks AI-generated…"));
      try {
        a.ai_check = await api("/v1/desk/attachments/" + encodeURIComponent(a.id) + "/ai-check" + (again ? "?again=true" : ""), { method: "POST" });
        draw();
      } catch (e) {
        if (e.status !== 401) box.replaceChildren(h("p", { class: "error" }, e.message), askBtn());
      }
    };
    const askBtn = () => h("button", { class: "btn ghost small", type: "button", onclick: () => run(false) }, "Check for AI");
    const pct = (x) => Math.round(x * 100) + "%";
    function draw() {
      const c = a.ai_check;
      if (!c) {
        box.replaceChildren(...(session.me.ai_check ? [askBtn(),
          h("p", { class: "muted small" }, "Sends the picture (without its metadata) to Hive's AI-image detector.")] : []));
        return;
      }
      const ai = c.ai_generated;
      const [cls, words] = ai >= 0.9 ? ["m-bad", "Very likely AI-generated"] : ai >= 0.6 ? ["m-bad", "Possibly AI-generated"]
        : ai > 0.2 ? ["m-unclear", "Unclear"] : ["m-good", "Likely not AI-generated"];
      box.replaceChildren(...[
        h("div", { class: "rhead" }, h("b", {}, "AI check"), pill(cls, words)),
        h("p", {}, "AI-generated: " + pct(ai) +
          (c.likely_source ? " · looks most like " + c.likely_source.name + " (" + pct(c.likely_source.score) + ")" : "") +
          (c.deepfake !== null && c.deepfake !== undefined ? " · deepfake (faces): " + pct(c.deepfake) : "")),
        c.inconclusive ? h("p", { class: "muted small" }, "Hive marked this inconclusive.") : null,
        h("p", { class: "muted small" }, "One signal, not proof. Detectors make mistakes both ways, especially with photos sent through WhatsApp or screenshots. Weigh it with the other checks."),
        h("p", { class: "muted small" }, "Checked by " + c.checked_by + " · " + fullDate(c.checked_at) + ". ",
          session.me.ai_check ? h("button", { class: "linkbtn", type: "button", onclick: () => run(true) }, "Check again") : null)
      ].filter(Boolean));
    }
    draw();
    return box;
  }

  /** Reverse image search: where else this picture appears online. */
  function webBox(a) {
    const box = h("div", { class: "websearch" });
    const run = async (again) => {
      box.replaceChildren(h("p", { class: "muted small", role: "status" }, "Searching the web for this picture…"));
      try {
        a.web_search = await api("/v1/desk/attachments/" + encodeURIComponent(a.id) + "/web-search" + (again ? "?again=true" : ""), { method: "POST" });
        draw();
      } catch (e) {
        if (e.status !== 401) box.replaceChildren(h("p", { class: "error" }, e.message), askBtn());
      }
    };
    const askBtn = () => h("button", { class: "btn ghost small", type: "button", onclick: () => run(false) }, "Search the web for this photo");
    function draw() {
      const w = a.web_search;
      if (!w) {
        box.replaceChildren(...(session.me.web_search ? [askBtn(),
          h("p", { class: "muted small" }, "Sends the photo (without its metadata) to Google to find pages that use it.")] : []));
        return;
      }
      const full = w.pages.filter((p) => p.match === "full").length;
      const head = w.pages_total
        ? (full ? `Found online: the same picture on ${full} page${full === 1 ? "" : "s"}` : "Similar pictures found online") +
          (w.pages_total > full ? `, ${w.pages_total - full} with part of it` : "") + "."
        : "Not found anywhere else online.";
      box.replaceChildren(...[
        h("div", { class: "rhead" }, h("b", {}, "Web search"),
          pill(full ? "m-bad" : w.pages_total ? "m-unclear" : "m-good", full ? "Already online" : w.pages_total ? "Similar online" : "Not found online")),
        h("p", {}, head),
        w.pages_total
          ? h("p", { class: "muted small" }, "Open the pages and check their dates. If the picture was online before this report, it's probably recycled from another time or place.")
          : h("p", { class: "muted small" }, "That doesn't prove it's new: many pictures are shared only on WhatsApp, which Google can't search."),
        w.pages.length
          ? h("ul", { class: "pages" }, w.pages.map((p) => h("li", {},
            h("a", { href: p.url, target: "_blank", rel: "noopener noreferrer nofollow" }, p.title || p.site),
            h("span", { class: "muted small" }, " · " + p.site + (p.match === "full" ? " · same picture" : " · part of it")))))
          : null,
        w.best_guess.length || w.entities.length
          ? h("p", { class: "muted small" }, "Google's guess: " + [...w.best_guess, ...w.entities.slice(0, 4).map((e) => e.name)].filter((x, i, all) => all.indexOf(x) === i).join(", ") +
            ". A guess about the picture, not a diagnosis.")
          : null,
        h("p", { class: "muted small" }, "Searched by " + w.searched_by + " · " + fullDate(w.searched_at) + ". ",
          session.me.web_search ? h("button", { class: "linkbtn", type: "button", onclick: () => run(true) }, "Search again") : null)
      ].filter(Boolean));
    }
    draw();
    return box;
  }

  /** What the original photo's metadata says, and the full metadata (with GPS) behind a logged click. */
  function metaBox(a) {
    const m = a.metadata;
    if (!m) return null;
    const LEVEL = { good: "✓", warn: "!", info: "i" };
    const facts = [m.camera && "Camera: " + m.camera, m.taken_at && "Taken: " + fullDate(m.taken_at),
      m.software && "Software: " + m.software].filter(Boolean);
    const box = h("div", { class: "meta" },
      h("b", {}, "Photo metadata"),
      h("ul", { class: "findings" }, m.findings.map((f) => h("li", { class: "f-" + f.level },
        h("span", { class: "fi", "aria-hidden": "true" }, LEVEL[f.level] || "i"),
        h("span", { class: "sr-only" }, f.level === "warn" ? "Check: " : f.level === "good" ? "OK: " : "Note: "), f.text))),
      facts.length ? h("p", { class: "muted small" }, facts.join(" · ")) : null,
      m.content_credentials && m.content_credentials.readable
        ? h("p", { class: "muted small" }, "Content Credentials: made with " + (m.content_credentials.made_with || "unknown") +
          (m.content_credentials.actions.length ? "; actions: " + m.content_credentials.actions.join(", ") : "") +
          ". Only the metadata was received, so they can't be matched to the exact image.")
        : null);
    if (a.has_full_metadata) {
      const btn = h("button", { class: "linkbtn", type: "button" }, "Show all metadata" + (m.has_gps ? ", including GPS location" : "") + " (logged)");
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const full = await api("/v1/desk/attachments/" + encodeURIComponent(a.id) + "/metadata");
          const tags = full.exiftool || {};
          const lat = tags["Composite:GPSLatitude"], lon = tags["Composite:GPSLongitude"];
          const rows = Object.entries(tags).sort(([x], [y]) => x.localeCompare(y));
          btn.replaceWith(h("div", { class: "fullmeta" },
            typeof lat === "number" && typeof lon === "number"
              ? h("p", {}, h("b", {}, "GPS: "), lat.toFixed(5) + ", " + lon.toFixed(5) + " ",
                h("a", { href: `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=15/${lat}/${lon}`, target: "_blank", rel: "noopener noreferrer" }, "Open map"),
                h("span", { class: "muted small" }, " Private: this can point to where the reporter lives."))
              : null,
            h("details", {}, h("summary", {}, rows.length + " metadata fields"),
              h("table", { class: "metatable" }, h("tbody", {}, rows.map(([k, v]) =>
                h("tr", {}, h("th", {}, k), h("td", {}, typeof v === "object" ? JSON.stringify(v) : String(v))))))),
            full.content_credentials
              ? h("details", {}, h("summary", {}, "Content Credentials (raw)"), h("pre", {}, JSON.stringify(full.content_credentials, null, 2)))
              : null,
            h("p", { class: "muted small" }, "Your viewing was logged.")));
        } catch (e) {
          if (e.status !== 401) toast(e.message, true);
          btn.disabled = false;
        }
      });
      box.append(btn);
    }
    return box;
  }

  /** Claude's reading of one photo, or a button to ask for it. */
  function readingBox(a) {
    const box = h("div", { class: "reading" });
    const run = async (again) => {
      box.replaceChildren(h("p", { class: "muted small", role: "status" }, "Claude is reading the photo. This can take up to a minute…"));
      try {
        a.reading = await api("/v1/desk/attachments/" + encodeURIComponent(a.id) + "/read" + (again ? "?again=true" : ""), { method: "POST" });
        draw();
      } catch (e) {
        if (e.status !== 401) { box.replaceChildren(h("p", { class: "error" }, e.message), askBtn()); }
      }
    };
    const askBtn = () => h("button", { class: "btn ghost small", type: "button", onclick: () => run(false) }, "Read with Claude");
    function draw() {
      const x = a.reading;
      if (!x) {
        box.replaceChildren(session.me.claude
          ? askBtn()
          : h("p", { class: "muted small" }, "Claude photo reading is off on this server."));
        return;
      }
      const MATCH = { consistent: ["good", "Fits the report"], unclear: ["", "Unclear"], inconsistent: ["bad", "Doesn't fit the report"] };
      const [cls, label] = MATCH[x.matches_report] || ["", x.matches_report];
      const part = (title, body) => body && (Array.isArray(body) ? body.length : body.trim())
        ? h("div", {}, h("b", {}, title), Array.isArray(body) ? h("ul", {}, body.map((t) => h("li", {}, t))) : h("p", {}, body))
        : null;
      box.replaceChildren(...[
        h("div", { class: "rhead" }, h("b", {}, "Claude's reading"), pill("m-" + (cls || "unclear"), label)),
        h("p", {}, x.description),
        part("Why", x.matches_report_why),
        part("Text in the photo", x.visible_text),
        part("Time and place clues", x.time_and_place_clues),
        part("Signs it's reused or edited", x.reuse_or_editing_signs),
        x.identifying_details.length
          ? h("div", { class: "note-box" }, h("b", {}, "Could identify someone: "), x.identifying_details.join("; "),
            ". Blur or crop before the photo goes anywhere.")
          : null,
        part("Checks to do", x.checks_to_do),
        h("p", { class: "muted small" }, "A suggestion, not a verdict. Asked by " + x.read_by + " · " + fullDate(x.read_at) + ". ",
          session.me.claude ? h("button", { class: "linkbtn", type: "button", onclick: () => run(true) }, "Read again") : null)].filter(Boolean));
    }
    draw();
    return box;
  }

  function workCard(r) {
    const status = h("select", { id: "w-status" },
      Object.entries(STATUS).map(([v, t]) => h("option", { value: v, selected: r.status === v }, t)));
    const assigned = h("select", { id: "w-assigned" },
      h("option", { value: "", selected: !r.assigned_to }, "Nobody"),
      session.me.team.map((t) => h("option", { value: t, selected: r.assigned_to === t }, t === session.me.label ? t + " (me)" : t)));
    const note = h("textarea", { id: "w-note", placeholder: "What did you check? Who did you call? What did you find?", maxlength: "4000" });
    const save = h("button", { class: "btn", type: "submit" }, "Save");
    const takeIt = r.assigned_to !== session.me.label
      ? h("button", { class: "btn ghost small", type: "button", onclick: () => { assigned.value = session.me.label; form.requestSubmit(); } }, "Assign to me")
      : null;
    const form = h("form", { class: "card" },
      h("h2", {}, "Work on this report"),
      h("label", { class: "field", for: "w-status" }, "Status", status),
      h("label", { class: "field", for: "w-assigned" }, "Assigned to", assigned),
      takeIt,
      h("label", { class: "field", for: "w-note" }, "Add a desk note", note),
      save);
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const body = {};
      if (status.value !== r.status) body.status = status.value;
      if (assigned.value !== (r.assigned_to || "")) body.assigned_to = assigned.value;
      if (note.value.trim()) body.note = note.value.trim();
      if (!Object.keys(body).length) { toast("Nothing changed"); return; }
      save.disabled = true;
      try {
        const updated = await api("/v1/desk/reports/" + encodeURIComponent(r.ref), { method: "PATCH", body });
        toast("Saved");
        draw(updated);
      } catch (e) {
        if (e.status !== 401) toast(e.message, true);
        save.disabled = false;
      }
    });
    return form;
  }

  function contactCard(r) {
    const box = h("div", { class: "contact" });
    if (!r.has_contact) {
      box.append(h("p", { class: "muted" }, "The reporter didn't leave contact details."));
    } else {
      const btn = h("button", { class: "btn warn", type: "button" }, "Show contact details");
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const full = await api("/v1/desk/reports/" + encodeURIComponent(r.ref) + "?include_contact=true");
          box.replaceChildren(
            h("div", { class: "value" }, full.contact || "(empty)"),
            h("p", { class: "muted small" }, "Your viewing was logged. Use it only to follow up on this report."));
        } catch (e) {
          if (e.status !== 401) toast(e.message, true);
          btn.disabled = false;
        }
      });
      box.append(
        h("p", { class: "note-box" }, "Contact details are private. Opening them is logged with your name."),
        btn);
    }
    return h("section", { class: "card" }, h("h2", {}, "Reporter contact"), box);
  }

  function notesCard(r) {
    return h("section", { class: "card" }, h("h2", {}, "Desk notes"),
      r.notes.length
        ? h("ul", { class: "notes" }, [...r.notes].reverse().map((n) => h("li", {},
          h("div", { class: "meta" }, n.author + " · " + fullDate(n.created_at)),
          h("div", { class: "body" }, n.body))))
        : h("p", { class: "muted" }, "No notes yet."));
  }
}

function openViewer(src) {
  if (!src) return;
  const close = () => { v.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const v = h("div", { class: "viewer", role: "dialog", "aria-modal": "true", "aria-label": "Photo", onclick: (e) => { if (e.target === v) close(); } },
    h("img", { src, alt: "Photo sent with this report" }),
    h("button", { class: "btn", type: "button", onclick: close }, "Close"));
  document.body.append(v);
  document.addEventListener("keydown", onKey);
  $("button", v).focus();
}

/* ---------- Fact-checks: list ---------- */

function fcHash(params) {
  const q = new URLSearchParams();
  for (const [k, v] of params) if (v) q.set(k, v);
  const s = q.toString();
  return "#/factchecks" + (s ? "?" + s : "");
}

async function renderFactChecks(view, params) {
  document.title = "Fact-checks · Kweli Afya desk";
  const state = {
    status: params.get("status") || "",
    topic: params.get("topic") || "",
    verdict: params.get("verdict") || "",
    q: params.get("q") || "",
    page: Math.max(1, parseInt(params.get("page") || "1", 10) || 1)
  };
  const go = (changes) => {
    const next = Object.assign({}, state, changes);
    if (!("page" in changes)) next.page = 1;
    location.hash = fcHash(Object.entries(next).map(([k, v]) => [k, k === "page" && v === 1 ? "" : v]));
  };
  const select = (label, key, options) => h("label", { class: "field" }, label,
    h("select", { onchange: (e) => go({ [key]: e.target.value }) },
      options.map(([v, t]) => h("option", { value: v, selected: state[key] === v }, t))));

  const search = h("input", { type: "search", value: state.q, placeholder: "Reference, claim or headline" });
  let searchTimer;
  search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { keepSearchFocus = true; go({ q: search.value.trim() }); }, 450);
  });

  const list = h("div", { class: "list", "aria-live": "polite" }, h("div", { class: "empty" }, "Loading fact-checks…"));
  const pager = h("div", { class: "pager" });
  const waiting = h("span", { class: "muted small" });

  view.replaceChildren(
    h("div", { class: "pagehead" },
      h("div", {}, h("h1", {}, "Fact-checks"), waiting),
      h("a", { class: "btn", href: "#/factchecks/new" }, "New fact-check")),
    h("p", { class: "muted small" }, "Internal only. Verdicts are written by the desk and approved by an editor before the newsroom uses them."),
    h("div", { class: "counts", role: "group", "aria-label": "Filter by stage" },
      [["", "All"], ...Object.entries(FC_STATUS)].map(([v, t]) =>
        h("button", { type: "button", class: "chip", "aria-pressed": String(state.status === v), onclick: () => go({ status: v }) }, t))),
    h("div", { class: "filters" },
      h("label", { class: "field search" }, "Search", search),
      select("Topic", "topic", [["", "All topics"], ...Object.entries(TOPIC)]),
      select("Verdict", "verdict", [["", "Any verdict"], ...Object.entries(VERDICT)])),
    list, pager);
  if (keepSearchFocus) {
    keepSearchFocus = false;
    search.focus();
    search.setSelectionRange(search.value.length, search.value.length);
  }

  try {
    const q = new URLSearchParams({ limit: CFG.pageSize, offset: (state.page - 1) * CFG.pageSize });
    for (const k of ["status", "topic", "verdict", "q"]) if (state[k]) q.set(k, state[k]);
    const res = await api("/v1/desk/factchecks?" + q, { raw: true });
    const rows = await res.json();
    const total = parseInt(res.headers.get("X-Total-Count") || String(rows.length), 10);
    api("/v1/desk/factchecks?status=in_review&limit=1", { raw: true })
      .then((r) => { const n = r.headers.get("X-Total-Count"); waiting.textContent = n && n !== "0" ? n + " waiting for approval" : ""; })
      .catch(() => {});

    if (!rows.length) {
      const filtered = state.status || state.topic || state.verdict || state.q;
      list.replaceChildren(h("div", { class: "empty" }, filtered
        ? "No fact-checks match these filters."
        : "No fact-checks yet. Start one from a claim report, or with New fact-check."));
      return;
    }
    list.replaceChildren(...rows.map((f) => h("a", { class: "row fc-row", href: "#/factchecks/" + encodeURIComponent(f.ref) },
      h("div", {}, h("div", { class: "ref" }, f.ref), h("div", { class: "when", title: fullDate(f.updated_at) }, "updated " + ago(f.updated_at))),
      h("div", { class: "what" },
        h("div", { class: "where" }, f.headline_en || f.claim),
        h("div", { class: "text" }, (TOPIC[f.topic] || f.topic) + " · " + HARM[f.harm] + " harm" +
          (f.headline_en ? " · Claim: " + f.claim : ""))),
      h("div", { class: "side" },
        h("div", {}, verdictPill(f.verdict), " ", fcStatusPill(f.status)),
        h("div", {}, `${f.reports} ${f.reports === 1 ? "report" : "reports"}` +
          ""),
        h("div", {}, "By " + f.created_by)))));

    const pages = Math.max(1, Math.ceil(total / CFG.pageSize));
    const from = (state.page - 1) * CFG.pageSize + 1;
    pager.replaceChildren(
      h("span", {}, `Showing ${from}–${from + rows.length - 1} of ${total}`),
      h("span", {},
        h("button", { class: "btn ghost small", type: "button", disabled: state.page <= 1, onclick: () => go({ page: state.page - 1 }) }, "Previous"),
        " ",
        h("button", { class: "btn ghost small", type: "button", disabled: state.page >= pages, onclick: () => go({ page: state.page + 1 }) }, "Next")));
  } catch (e) {
    if (e.status !== 401) list.replaceChildren(h("div", { class: "empty" }, h("p", { class: "error" }, e.message)));
  }
}

/* ---------- Fact-checks: start one ---------- */

async function renderNewFactCheck(view, params) {
  document.title = "New fact-check · Kweli Afya desk";
  const fromReport = params.get("report") || "";
  let report = null;
  if (fromReport) {
    try { report = await api("/v1/desk/reports/" + encodeURIComponent(fromReport)); } catch { /* start blank */ }
  }
  const claim = h("textarea", { id: "n-claim", required: true, maxlength: "4000" }, report ? report.text : "");
  const topic = h("select", { id: "n-topic" }, Object.entries(TOPIC).map(([v, t]) => h("option", { value: v, selected: v === "other" }, t)));
  const harmHint = h("p", { class: "muted small" });
  const harm = h("select", { id: "n-harm" }, Object.entries(HARM).map(([v, t]) => h("option", { value: v }, t)));
  const syncHarm = () => {
    harm.value = DEFAULT_HARM[topic.value] || "low";
    harmHint.textContent = HARM_HINT[harm.value];
  };
  topic.addEventListener("change", syncHarm);
  harm.addEventListener("change", () => {
    harmHint.textContent = HARM_HINT[harm.value];
  });
  syncHarm();
  const err = h("p", { class: "error", role: "alert", hidden: true });
  const save = h("button", { class: "btn", type: "submit" }, "Start fact-check");

  const form = h("form", { class: "card stackform" },
    h("h1", {}, "New fact-check"),
    report ? h("p", { class: "note-box" }, "Starting from report ", h("a", { href: "#/reports/" + encodeURIComponent(report.ref) }, report.ref),
      ". It will be linked, and its status set to Sent to fact-check.") : null,
    h("label", { class: "field", for: "n-claim" }, "The claim, as people are sharing it", claim),
    h("p", { class: "muted small" }, "Write the claim itself, not your verdict. You can tidy the wording from the report."),
    h("div", { class: "two" },
      h("label", { class: "field", for: "n-topic" }, "Topic", topic),
      h("label", { class: "field", for: "n-harm" }, "Possible harm", harm)),
    harmHint, err,
    h("div", { class: "btnrow" }, save,
      h("a", { class: "btn ghost", href: report ? "#/reports/" + encodeURIComponent(report.ref) : "#/factchecks" }, "Cancel")));

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (claim.value.trim().length < 5) { err.textContent = "Write the claim in at least a few words."; err.hidden = false; return; }
    save.disabled = true; err.hidden = true;
    try {
      const fc = await api("/v1/desk/factchecks", { method: "POST", body: {
        claim: claim.value.trim(), topic: topic.value, harm: harm.value, report_refs: report ? [report.ref] : []
      } });
      toast("Fact-check " + fc.ref + " started");
      location.hash = "#/factchecks/" + encodeURIComponent(fc.ref);
    } catch (e) {
      if (e.status !== 401) { err.textContent = e.message; err.hidden = false; }
      save.disabled = false;
    }
  });
  view.replaceChildren(h("a", { class: "back", href: "#/factchecks" }, "← All fact-checks"), form);
  claim.focus();
}

/* ---------- Fact-checks: one ---------- */

async function renderFactCheck(view, ref) {
  document.title = ref + " · Kweli Afya desk";
  view.replaceChildren(h("div", { class: "empty" }, "Loading " + ref + "…"));
  let fc;
  try {
    fc = await api("/v1/desk/factchecks/" + encodeURIComponent(ref));
  } catch (e) {
    if (e.status !== 401) {
      view.replaceChildren(h("a", { class: "back", href: "#/factchecks" }, "← All fact-checks"),
        h("div", { class: "empty" }, h("p", { class: "error" }, e.status === 404 ? "No fact-check with reference " + ref + "." : e.message)));
    }
    return;
  }
  const path = "/v1/desk/factchecks/" + encodeURIComponent(ref);
  let dirty = false;
  const leaveGuard = (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
  window.addEventListener("beforeunload", leaveGuard);
  onLeave(() => window.removeEventListener("beforeunload", leaveGuard));

  async function act(fn, okMsg) {
    try {
      const next = await fn();
      dirty = false;
      if (okMsg) toast(okMsg);
      draw(next);
      return true;
    } catch (e) {
      if (e.status !== 401) toast(e.message, true);
      return false;
    }
  }

  draw(fc);

  function draw(fc) {
    const locked = fc.status === "approved";
    const head = h("section", { class: "card" },
      h("div", { class: "pagehead" },
        h("div", {}, h("p", { class: "muted small" }, fc.ref + " · " + (TOPIC[fc.topic] || fc.topic) + " · " + HARM[fc.harm] + " harm"),
          h("h1", {}, fc.headline_en || fc.claim)),
        h("div", {}, verdictPill(fc.verdict), " ", fcStatusPill(fc.status))),
      h("p", { class: "muted" }, stageText(fc)));

    view.replaceChildren(
      h("a", { class: "back", href: "#/factchecks" }, "← All fact-checks"),
      h("div", { class: "detail" },
        h("div", { class: "main" }, head, locked ? approvedView(fc) : editor(fc), reviewCard(fc)),
        h("aside", { class: "side" }, linksCard(fc), historyCard(fc))));
  }

  function stageText(fc) {
    if (fc.status === "draft") return "Draft. Write the verdict and explanation, then send it to an editor for approval. At least one source is needed.";
    if (fc.status === "in_review") return "Waiting for an editor to approve it. Anyone can still edit it until then.";
    return "Approved " + fullDate(fc.approved_at) + " by " + fc.approved_by.map((a) => a.by).join(" and ") + ". Changes are made as dated corrections.";
  }

  function editor(fc) {
    const claim = h("textarea", { id: "f-claim", maxlength: "4000" }, fc.claim);
    const topic = h("select", { id: "f-topic" }, Object.entries(TOPIC).map(([v, t]) => h("option", { value: v, selected: fc.topic === v }, t)));
    const harm = h("select", { id: "f-harm" }, Object.entries(HARM).map(([v, t]) => h("option", { value: v, selected: fc.harm === v }, t)));
    const verdicts = h("div", { class: "vchoice", role: "radiogroup", "aria-labelledby": "f-vlab" },
      Object.entries(VERDICT).map(([v, t]) => h("label", {},
        h("input", { type: "radio", name: "f-verdict", value: v, checked: fc.verdict === v }), pill("v-" + v, t))));
    const hEn = h("input", { type: "text", id: "f-hen", maxlength: "300", value: fc.headline_en || "", placeholder: "e.g. No, the malaria vaccine does not cause infertility" });
    const hSw = h("input", { type: "text", id: "f-hsw", maxlength: "300", value: fc.headline_sw || "" });
    const eEn = h("textarea", { id: "f-een", maxlength: "8000", rows: "6", placeholder: "What we found, in plain language, and why." }, fc.explanation_en || "");
    const eSw = h("textarea", { id: "f-esw", maxlength: "8000", rows: "6" }, fc.explanation_sw || "");
    const sourceRows = h("div", { class: "sources" });
    const addSource = (s = { title: "", url: "" }) => {
      const title = h("input", { type: "text", value: s.title, placeholder: "Source, e.g. Ministry of Health circular, 3 Dec 2026", "aria-label": "Source title" });
      const url = h("input", { type: "url", value: s.url, placeholder: "https://…", "aria-label": "Source link" });
      const row = h("div", { class: "srcrow" }, title, url,
        h("button", { type: "button", class: "btn ghost small", "aria-label": "Remove source", onclick: () => { row.remove(); dirty = true; } }, "Remove"));
      sourceRows.append(row);
    };
    (fc.sources.length ? fc.sources : [{ title: "", url: "" }]).forEach(addSource);
    const exName = h("input", { type: "text", id: "f-exname", maxlength: "200", value: fc.expert_name || "",
      placeholder: "e.g. Dr. A. Mwangi, paediatrician, Kisumu County Referral Hospital" });
    const exNote = h("textarea", { id: "f-exnote", maxlength: "4000", rows: "3",
      placeholder: "What they told you, and when" }, fc.expert_note || "");
    const expert = h("details", { class: "expert", open: !!(fc.expert_name || fc.expert_note) },
      h("summary", {}, "Health expert consulted (optional)"),
      h("p", { class: "muted small" }, "If you asked a doctor, nurse, pharmacist or other health expert, note who and what they said. Recommended for high-harm claims."),
      h("label", { class: "field", for: "f-exname" }, "Name and role", exName),
      h("label", { class: "field", for: "f-exnote" }, "What they said", exNote));

    const err = h("p", { class: "error", role: "alert", hidden: true });
    const save = h("button", { class: "btn", type: "submit" }, "Save");
    const send = fc.status === "draft"
      ? h("button", { class: "btn ghost", type: "button" }, "Send for approval")
      : null;
    const form = h("form", { class: "card stackform", oninput: () => { dirty = true; } },
      h("h2", {}, "Verdict and explanation"),
      fc.status === "in_review" && fc.approvals ? h("p", { class: "note-box" }, "Saving changes now clears the approval, so the editor approves the final text.") : null,
      h("label", { class: "field", for: "f-claim" }, "The claim", claim),
      h("div", { class: "two" },
        h("label", { class: "field", for: "f-topic" }, "Topic", topic),
        h("label", { class: "field", for: "f-harm" }, "Possible harm", harm)),
      h("div", { class: "field" }, h("span", { id: "f-vlab" }, "Verdict"), verdicts),
      h("div", { class: "two" },
        h("label", { class: "field", for: "f-hen" }, "Headline (English)", hEn),
        h("label", { class: "field", for: "f-hsw" }, "Headline (Kiswahili, optional)", hSw)),
      h("label", { class: "field", for: "f-een" }, "What we found (English)", eEn),
      h("label", { class: "field", for: "f-esw" }, "What we found (Kiswahili, optional)", eSw),
      h("div", { class: "field" }, h("span", {}, "Sources (at least one)"), sourceRows,
        h("button", { type: "button", class: "btn ghost small addsrc", onclick: () => addSource() }, "Add a source")),
      expert,
      err,
      h("div", { class: "btnrow" }, save, send));

    const body = () => ({
      claim: claim.value.trim(), topic: topic.value, harm: harm.value,
      verdict: (form.querySelector("input[name=f-verdict]:checked") || {}).value || "",
      headline_en: hEn.value.trim(), headline_sw: hSw.value.trim(),
      explanation_en: eEn.value.trim(), explanation_sw: eSw.value.trim(),
      sources: [...sourceRows.querySelectorAll(".srcrow")]
        .map((r) => ({ title: r.children[0].value.trim(), url: r.children[1].value.trim() }))
        .filter((s) => s.title || s.url)
        .map((s) => ({ title: s.title || s.url, url: s.url })),
      expert_name: exName.value.trim(), expert_note: exNote.value.trim()
    });
    const saveNow = async () => {
      err.hidden = true;
      if (claim.value.trim().length < 5) { err.textContent = "The claim can't be empty."; err.hidden = false; return false; }
      return act(() => api(path, { method: "PATCH", body: body() }), "Saved");
    };
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      save.disabled = true;
      if (!(await saveNow())) save.disabled = false;
    });
    if (send) {
      send.addEventListener("click", async () => {
        send.disabled = true;
        try {
          await api(path, { method: "PATCH", body: body() });
          dirty = false;
          const next = await api(path + "/submit", { method: "POST" });
          toast("Sent for approval");
          draw(next);
        } catch (e) {
          if (e.status !== 401) { err.textContent = e.message; err.hidden = false; }
          send.disabled = false;
        }
      });
    }
    return form;
  }

  function approvedView(fc) {
    return h("section", { class: "card stackform" },
      h("h2", {}, "Verdict and explanation"),
      h("div", {}, verdictPill(fc.verdict)),
      h("h3", {}, fc.headline_en),
      fc.headline_sw ? h("p", { class: "muted" }, "Kiswahili: ", fc.headline_sw) : null,
      h("p", { class: "reporttext" }, fc.explanation_en),
      fc.explanation_sw ? h("details", {}, h("summary", {}, "Kiswahili explanation"), h("p", { class: "reporttext" }, fc.explanation_sw)) : null,
      h("div", {}, h("h3", {}, "The claim"), h("p", { class: "muted" }, fc.claim)),
      fc.sources.length ? h("div", {}, h("h3", {}, "Sources"), h("ul", { class: "srclist" }, fc.sources.map((s) =>
        h("li", {}, s.url ? h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, s.title) : s.title)))) : null,
      fc.expert_name || fc.expert_note ? h("div", {}, h("h3", {}, "Health expert consulted"),
        fc.expert_name ? h("p", {}, h("b", {}, fc.expert_name)) : null,
        fc.expert_note ? h("p", { class: "reporttext" }, fc.expert_note) : null) : null,
      fc.corrections.length ? h("div", {}, h("h3", {}, "Corrections"), h("ul", { class: "notes" }, fc.corrections.map((c) =>
        h("li", {}, h("div", { class: "meta" }, c.by + " · " + fullDate(c.at) +
          (c.verdict_to ? ` · verdict changed from ${VERDICT[c.verdict_from] || c.verdict_from} to ${VERDICT[c.verdict_to] || c.verdict_to}` : "")),
        h("div", { class: "body" }, c.note))))) : null);
  }

  function reviewCard(fc) {
    const me = session.me;
    if (fc.status === "in_review" && me.is_editor) {
      const note = h("textarea", { id: "r-note", placeholder: "What needs to change? Required to send it back.", maxlength: "4000" });
      const approve = h("button", { class: "btn", type: "button", disabled: !fc.can_approve },
        "Approve fact-check");
      approve.addEventListener("click", () => { approve.disabled = true; act(() => api(path + "/approve", { method: "POST" }), "Approval recorded"); });
      const back = h("button", { class: "btn ghost", type: "button" }, "Send back to the desk");
      back.addEventListener("click", () => {
        if (!note.value.trim()) { toast("Say what needs to change first", true); note.focus(); return; }
        act(() => api(path + "/send-back", { method: "POST", body: { note: note.value.trim() } }), "Sent back to the desk");
      });
      const why = fc.can_approve ? null : h("p", { class: "muted small" },
        fc.created_by === me.label ? "You started this fact-check, so another editor must approve it."
          : "");
      return h("section", { class: "card stackform review" },
        h("h2", {}, "Editor approval"),
        h("p", { class: "muted small" }, "Check the verdict, headline, explanation and sources above. Your approval is recorded with your name, and the fact-check is then locked."),
        why,
        h("div", { class: "btnrow" }, approve),
        h("label", { class: "field", for: "r-note" }, "Or send it back with a note", note),
        h("div", { class: "btnrow" }, back));
    }
    if (fc.status === "approved" && me.is_editor) {
      const note = h("textarea", { id: "c-note", placeholder: "What changed, and why", maxlength: "4000" });
      const verdict = h("select", { id: "c-verdict" }, h("option", { value: "" }, "Keep the current verdict"),
        Object.entries(VERDICT).filter(([v]) => v !== fc.verdict).map(([v, t]) => h("option", { value: v }, "Change to " + t)));
      const add = h("button", { class: "btn", type: "button" }, "Add correction");
      add.addEventListener("click", () => {
        if (note.value.trim().length < 5) { toast("Describe the correction first", true); note.focus(); return; }
        add.disabled = true;
        act(() => api(path + "/corrections", { method: "POST", body: { note: note.value.trim(), verdict: verdict.value || null } }), "Correction added")
          .then((ok) => { if (!ok) add.disabled = false; });
      });
      return h("section", { class: "card stackform" }, h("h2", {}, "Add a correction"),
        h("p", { class: "muted small" }, "Corrections are dated and kept, so the newsroom can see what changed."),
        h("label", { class: "field", for: "c-note" }, "Correction", note),
        h("label", { class: "field", for: "c-verdict" }, "Verdict", verdict),
        h("div", { class: "btnrow" }, add));
    }
    if (fc.status === "in_review") {
      return h("section", { class: "card" }, h("h2", {}, "Editor approval"),
        h("p", { class: "muted" }, "Waiting for " + (me.editors.length ? "an editor (" + me.editors.join(", ") + ")" : "an editor") + "."));
    }
    return null;
  }

  function linksCard(fc) {
    const input = h("input", { type: "text", placeholder: "Report reference, e.g. KA-261214-JBTR", "aria-label": "Report reference to link" });
    const add = h("button", { class: "btn small", type: "submit" }, "Link");
    const form = h("form", { class: "linkform" }, input, add);
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const r = input.value.trim();
      if (!r) return;
      act(() => api(path + "/links", { method: "POST", body: { report_ref: r } }), "Report linked");
    });
    return h("section", { class: "card" },
      h("h2", {}, "Reports of this claim (" + fc.reports + ")"),
      fc.linked_reports.length
        ? h("ul", { class: "minilist" }, fc.linked_reports.map((r) => h("li", {},
          h("div", {}, h("a", { href: "#/reports/" + encodeURIComponent(r.ref) }, r.ref),
            h("div", { class: "muted small" }, r.county + " · " + ago(r.created_at))),
          h("button", { class: "btn ghost small", type: "button", "aria-label": "Unlink " + r.ref,
            onclick: () => act(() => api(path + "/links/" + encodeURIComponent(r.ref), { method: "DELETE" }), "Report unlinked") }, "Unlink"))))
        : h("p", { class: "muted" }, "No reports linked yet."),
      h("p", { class: "muted small" }, "Link other reports of the same claim, so you can see how widely it's spreading."),
      form);
  }

  function historyCard(fc) {
    return h("section", { class: "card" }, h("h2", {}, "History"),
      h("ul", { class: "notes" }, fc.history.map((e) => h("li", {},
        h("div", { class: "meta" }, fullDate(e.at)),
        h("div", { class: "body" }, e.actor + " " + (HISTORY[e.action] || e.action) +
          (e.details.report ? " " + e.details.report : "") +
          (e.details.note ? ": “" + e.details.note + "”" : "") +
          (e.details.approvals_cleared ? " (approval cleared)" : ""))))));
  }
}

/* ---------- Story leads ---------- */

async function renderLeads(view, params) {
  document.title = "Story leads · Kweli Afya desk";
  const state = { status: params.get("status") || "", q: params.get("q") || "" };
  const go = (changes) => {
    const q = new URLSearchParams(Object.assign({}, state, changes));
    for (const [k, v] of [...q]) if (!v) q.delete(k);
    location.hash = "#/leads" + (q.toString() ? "?" + q : "");
  };
  const search = h("input", { type: "search", value: state.q, placeholder: "Reference, headline or summary" });
  let t;
  search.addEventListener("input", () => {
    clearTimeout(t);
    t = setTimeout(() => { keepSearchFocus = true; go({ q: search.value.trim() }); }, 450);
  });
  const list = h("div", { class: "list" }, h("div", { class: "empty" }, "Loading story leads…"));
  const newBtn = h("button", { class: "btn", type: "button", onclick: () => startLead({}, newBtn) }, "New story lead");

  view.replaceChildren(
    h("div", { class: "pagehead" },
      h("div", {}, h("h1", {}, "Story leads"),
        h("p", { class: "muted small" }, "Internal briefs for the Willow Health Media newsroom. Nothing is published from here.")),
      newBtn),
    h("div", { class: "filters" },
      h("div", { class: "counts", role: "group", "aria-label": "Show leads" },
        [["", "All"], ["draft", "Drafts"], ["sent", "Sent to newsroom"]].map(([v, txt]) =>
          h("button", { type: "button", class: "chip", "aria-pressed": String(state.status === v), onclick: () => go({ status: v }) }, txt))),
      h("label", { class: "field search" }, "Search", search)),
    list);
  if (keepSearchFocus) { keepSearchFocus = false; search.focus(); }

  const q = new URLSearchParams({ limit: 100 });
  for (const k of ["status", "q"]) if (state[k]) q.set(k, state[k]);
  try {
    const rows = await api("/v1/desk/leads?" + q);
    list.replaceChildren(...(rows.length ? rows.map((l) => h("a", { class: "row lead-row", href: "#/leads/" + encodeURIComponent(l.ref) },
      h("div", {}, h("div", { class: "ref" }, l.ref), h("div", { class: "when", title: fullDate(l.updated_at) }, ago(l.updated_at))),
      h("div", { class: "what" },
        h("div", { class: "where" }, l.title || "No headline yet"),
        h("div", { class: "text" }, [l.county, l.alert_ref ? "from alert " + l.alert_ref : "",
          l.reports + (l.reports === 1 ? " report" : " reports"), l.fact_checks ? l.fact_checks + " fact-check" + (l.fact_checks === 1 ? "" : "s") : ""]
          .filter(Boolean).join(" · "))),
      h("div", { class: "side" }, h("div", {}, verificationPill(l.verification), " ", leadStatusPill(l.status)),
        h("div", {}, l.status === "sent" ? "Sent by " + l.sent_by : "By " + l.created_by))))
      : [h("div", { class: "empty" }, state.status || state.q ? "No story leads match." :
        "No story leads yet. Start one from an alert, a report, or with New story lead.")]));
  } catch (e) {
    if (e.status !== 401) list.replaceChildren(h("div", { class: "empty" }, h("p", { class: "error" }, e.message)));
  }
}

async function renderLead(view, ref) {
  document.title = ref + " · Kweli Afya desk";
  const path = "/v1/desk/leads/" + encodeURIComponent(ref);
  view.replaceChildren(h("div", { class: "empty" }, "Loading " + ref + "…"));
  let lead;
  try {
    lead = await api(path);
  } catch (e) {
    if (e.status !== 401) {
      view.replaceChildren(h("a", { class: "back", href: "#/leads" }, "← All story leads"),
        h("div", { class: "empty" }, h("p", { class: "error" }, e.status === 404 ? "No story lead with reference " + ref + "." : e.message)));
    }
    return;
  }
  const objectUrls = [];
  onLeave(() => objectUrls.forEach((u) => URL.revokeObjectURL(u)));
  let dirty = false;
  let currentBody = null; // returns the editor's values, while the editor is shown
  const leaveGuard = (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
  window.addEventListener("beforeunload", leaveGuard);
  onLeave(() => window.removeEventListener("beforeunload", leaveGuard));

  async function act(fn, okMsg) {
    try {
      const next = await fn();
      dirty = false;
      if (okMsg) toast(okMsg);
      draw(next);
      return true;
    } catch (e) {
      if (e.status !== 401) toast(e.message, true);
      return false;
    }
  }
  /** Save unsaved edits first, so template, copy and send work on what's on screen. */
  const saveFirst = async () => { if (dirty && currentBody) { await api(path, { method: "PATCH", body: currentBody() }); dirty = false; } };

  draw(lead);

  function draw(lead) {
    const draft = lead.status === "draft";
    const head = h("section", { class: "card" },
      h("div", { class: "pagehead" },
        h("div", {}, h("p", { class: "muted small" }, [lead.ref, lead.county, lead.topic ? TOPIC[lead.topic] : "",
          lead.alert_ref ? "from alert " + lead.alert_ref : ""].filter(Boolean).join(" · ")),
          h("h1", {}, lead.title || "New story lead")),
        h("div", {}, verificationPill(lead.verification), " ", leadStatusPill(lead.status))),
      h("p", { class: "muted" }, draft
        ? "Tick the source material, fill the brief (by hand or from the template), then copy it to the newsroom and mark it as sent."
        : "Sent to the newsroom " + fullDate(lead.sent_at) + " by " + lead.sent_by + ". Reopen it to make changes."),
      actionsRow(lead));
    currentBody = null;
    view.replaceChildren(
      h("a", { class: "back", href: "#/leads" }, "← All story leads"),
      h("div", { class: "detail" },
        h("div", { class: "main" }, head, draft ? editor(lead) : readView(lead)),
        h("aside", { class: "side" }, materialCard(lead), photoCard(lead), historyCard(lead))));
  }

  function actionsRow(lead) {
    const copy = h("button", { class: "btn", type: "button" }, "Copy brief");
    copy.addEventListener("click", async () => {
      copy.disabled = true;
      try {
        await saveFirst();
        const { text } = await api(path + "/brief", { method: "POST" });
        try {
          await navigator.clipboard.writeText(text);
          toast("Brief copied. Paste it into the newsroom's tools.");
        } catch {
          showBrief(text);
        }
        draw(await api(path));
      } catch (e) {
        if (e.status !== 401) toast(e.message, true);
        copy.disabled = false;
      }
    });
    const preview = h("button", { class: "btn ghost", type: "button" }, "Preview brief");
    preview.addEventListener("click", async () => {
      try { await saveFirst(); showBrief((await api(path + "/brief", { method: "POST" })).text); draw(await api(path)); }
      catch (e) { if (e.status !== 401) toast(e.message, true); }
    });
    if (lead.status === "sent") {
      return h("div", { class: "btnrow" }, copy, preview,
        h("button", { class: "btn ghost", type: "button", onclick: () => act(() => api(path + "/reopen", { method: "POST" }), "Reopened") }, "Reopen to edit"));
    }
    const sent = h("button", { class: "btn ghost", type: "button" }, "Mark as sent to newsroom");
    sent.addEventListener("click", async () => {
      sent.disabled = true;
      try { await saveFirst(); } catch (e) { if (e.status !== 401) toast(e.message, true); sent.disabled = false; return; }
      if (!(await act(() => api(path + "/sent", { method: "POST" }), "Marked as sent to the newsroom"))) sent.disabled = false;
    });
    return h("div", { class: "btnrow" }, copy, preview, sent);
  }

  function showBrief(text) {
    const area = h("textarea", { readonly: true, rows: "18", "aria-label": "Story lead brief" }, text);
    const close = () => { v.remove(); document.removeEventListener("keydown", onKey); };
    const onKey = (e) => { if (e.key === "Escape") close(); };
    const v = h("div", { class: "viewer brief", role: "dialog", "aria-modal": "true", "aria-label": "Brief",
      onclick: (e) => { if (e.target === v) close(); } },
      h("div", { class: "card stackform" }, h("h2", {}, "Brief for the newsroom"),
        h("p", { class: "muted small" }, "Plain text. Select all and copy it if the Copy button didn't work."),
        area, h("div", { class: "btnrow" }, h("button", { class: "btn", type: "button", onclick: close }, "Close"))));
    document.body.append(v);
    document.addEventListener("keydown", onKey);
    area.focus();
    area.select();
  }

  function editor(lead) {
    const sel = (id, value, options) => h("select", { id }, options.map(([v, t]) => h("option", { value: v, selected: (value || "") === v }, t)));
    const verification = sel("l-ver", lead.verification, Object.entries(VERIFICATION));
    const county = sel("l-county", lead.county, [["", "Not one county"], ...COUNTIES.map((c) => [c, c])]);
    const topic = sel("l-topic", lead.topic, [["", "No topic"], ...Object.entries(TOPIC)]);
    const box = (id, label, value, rows, hint) => {
      const el = h("textarea", { id, rows: String(rows), maxlength: "8000", placeholder: hint || "" }, value || "");
      return [h("label", { class: "field", for: id }, label, el), el];
    };
    const title = h("input", { type: "text", id: "l-title", maxlength: "300", value: lead.title || "", placeholder: "Working headline for the newsroom" });
    const [summaryF, summary] = box("l-summary", "Summary", lead.summary, 4, "Two or three sentences: what happened, where, and how sure we are.");
    const [knownF, known] = box("l-known", "What we know", lead.known, 6, "One point per line, each with its source.");
    const [unknownF, unknown] = box("l-unknown", "What we don't know yet", lead.unknown, 4);
    const [followF, follow] = box("l-follow", "Follow-up with the reporter", lead.reporter_followup, 3, "What to ask. The desk makes contact; don't put contact details here.");
    const [anglesF, angles] = box("l-angles", "Possible angles", lead.angles, 3);
    const [adviceF, advice] = box("l-advice", "Public-health advice the story should carry", lead.advice, 4, "Check it against current Ministry of Health guidance.");
    const sourceRows = h("div", { class: "sources" });
    const addSource = (s = { title: "", url: "" }) => {
      const t = h("input", { type: "text", value: s.title, placeholder: "Source, e.g. County health department statement", "aria-label": "Source title" });
      const u = h("input", { type: "url", value: s.url, placeholder: "https://…", "aria-label": "Source link" });
      const row = h("div", { class: "srcrow" }, t, u,
        h("button", { type: "button", class: "btn ghost small", "aria-label": "Remove source", onclick: () => { row.remove(); dirty = true; } }, "Remove"));
      sourceRows.append(row);
    };
    (lead.sources.length ? lead.sources : [{ title: "", url: "" }]).forEach(addSource);

    const hasMaterial = lead.reports || lead.fact_checks;
    const fill = h("button", { class: "btn ghost", type: "button", disabled: !hasMaterial,
      title: hasMaterial ? "" : "Tick some source material first" }, "Fill from template");
    fill.addEventListener("click", async () => {
      fill.disabled = true;
      try { await saveFirst(); } catch (e) { if (e.status !== 401) toast(e.message, true); fill.disabled = false; return; }
      if (!(await act(() => api(path + "/template", { method: "POST" }), "Empty parts filled from the template. Check every line before sending."))) fill.disabled = false;
    });
    const draftBtn = session.me.claude
      ? h("button", { class: "btn ghost", type: "button", disabled: !hasMaterial,
        title: hasMaterial ? "" : "Tick some source material first" }, "Draft with Claude")
      : null;
    if (draftBtn) {
      draftBtn.addEventListener("click", async () => {
        draftBtn.disabled = true;
        draftBtn.textContent = "Claude is drafting…";
        try { await saveFirst(); } catch (e) { if (e.status !== 401) toast(e.message, true); draftBtn.disabled = false; draftBtn.textContent = "Draft with Claude"; return; }
        if (!(await act(() => api(path + "/draft", { method: "POST" }), "Claude filled the empty boxes. Check every line before sending."))) {
          draftBtn.disabled = false;
          draftBtn.textContent = "Draft with Claude";
        }
      });
    }
    const save = h("button", { class: "btn", type: "submit" }, "Save");
    const form = h("form", { class: "card stackform", oninput: () => { dirty = true; }, onchange: () => { dirty = true; } },
      h("h2", {}, "The brief"),
      h("div", { class: "note-box" }, h("b", {}, "Before it goes to the newsroom: "),
        "mark unverified reports as unverified; don't name a disease unless health authorities have confirmed it; " +
        "never name or identify reporters or patients; name roles to contact, not people."),
      h("div", { class: "btnrow" }, fill, draftBtn),
      h("p", { class: "muted small" }, "Both fill only empty boxes, from the ticked material. The template never copies report text. " +
        (draftBtn ? "Claude reads the report text and photo readings (never contact details), and is told not to name people or diseases; " +
          "it can still make mistakes, so check every line." : "")),
      h("div", { class: "three" },
        h("label", { class: "field", for: "l-ver" }, "Verification", verification),
        h("label", { class: "field", for: "l-county" }, "County", county),
        h("label", { class: "field", for: "l-topic" }, "Topic", topic)),
      h("label", { class: "field", for: "l-title" }, "Working headline", title),
      summaryF, knownF, unknownF, followF, anglesF, adviceF,
      h("div", { class: "field" }, h("span", {}, "Sources"), sourceRows,
        h("button", { type: "button", class: "btn ghost small addsrc", onclick: () => addSource() }, "Add a source")),
      h("div", { class: "btnrow" }, save));

    currentBody = () => ({
      verification: verification.value, county: county.value, topic: topic.value, title: title.value.trim(),
      summary: summary.value, known: known.value, unknown: unknown.value, reporter_followup: follow.value,
      angles: angles.value, advice: advice.value,
      sources: [...sourceRows.querySelectorAll(".srcrow")]
        .map((r) => ({ title: r.children[0].value.trim(), url: r.children[1].value.trim() }))
        .filter((s) => s.title || s.url)
        .map((s) => ({ title: s.title || s.url, url: s.url }))
    });
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      save.disabled = true;
      if (!(await act(() => api(path, { method: "PATCH", body: currentBody() }), "Saved"))) save.disabled = false;
    });
    return form;
  }

  function readView(lead) {
    const part = (label, text) => text ? h("div", {}, h("h3", {}, label), h("p", { class: "reporttext" }, text)) : null;
    return h("section", { class: "card stackform" }, h("h2", {}, "The brief"),
      part("Summary", lead.summary), part("What we know", lead.known), part("What we don't know yet", lead.unknown),
      part("Follow-up with the reporter", lead.reporter_followup), part("Possible angles", lead.angles),
      part("Public-health advice", lead.advice),
      lead.sources.length ? h("div", {}, h("h3", {}, "Sources"), h("ul", { class: "srclist" }, lead.sources.map((s) =>
        h("li", {}, s.url ? h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, s.title) : s.title)))) : null);
  }

  function materialCard(lead) {
    const draft = lead.status === "draft";
    const picker = h("div", { class: "picker" });
    const choose = h("button", { class: "btn ghost small", type: "button", hidden: !draft }, "Choose material");
    choose.addEventListener("click", () => openPicker(false));

    async function openPicker(allCounties) {
      choose.hidden = true;
      picker.replaceChildren(h("p", { class: "muted small" }, "Loading…"));
      let opts;
      try {
        opts = await api(path + "/options" + (allCounties ? "?all_counties=true" : ""));
      } catch (e) {
        if (e.status !== 401) picker.replaceChildren(h("p", { class: "error" }, e.message));
        return;
      }
      const ticked = new Set([...lead.linked_reports.map((r) => r.ref), ...lead.linked_fact_checks.map((f) => f.ref)]);
      const tick = (ref, label, sub) => h("label", { class: "tick" },
        h("input", { type: "checkbox", value: ref, checked: ticked.has(ref) }),
        h("span", {}, h("b", {}, ref), " ", label, sub ? h("span", { class: "muted small" }, " · " + sub) : null));
      const saveBtn = h("button", { class: "btn small", type: "button" }, "Save material");
      saveBtn.addEventListener("click", async () => {
        const picked = [...picker.querySelectorAll("input:checked")].map((i) => i.value);
        const reports = picked.filter((r) => !r.startsWith("FC-"));
        const fcs = picked.filter((r) => r.startsWith("FC-"));
        saveBtn.disabled = true;
        try { await saveFirst(); } catch (e) { if (e.status !== 401) toast(e.message, true); saveBtn.disabled = false; return; }
        if (!(await act(() => api(path + "/material", { method: "PUT", body: { report_refs: reports, fact_check_refs: fcs } }), "Material saved"))) saveBtn.disabled = false;
      });
      picker.replaceChildren(
        h("h3", {}, "Incident reports, last 7 days" + (allCounties || !lead.county ? "" : " · " + lead.county)),
        opts.reports.length
          ? h("div", { class: "ticks" }, opts.reports.map((r) => tick(r.ref, [r.place, CATEGORY[r.category] || r.category].filter(Boolean).join(", "),
            [r.county, STATUS[r.status], ago(r.created_at)].join(" · "))))
          : h("p", { class: "muted small" }, "No recent incident reports."),
        lead.county && !allCounties
          ? h("button", { class: "btn ghost small", type: "button", onclick: () => openPicker(true) }, "Show all counties")
          : null,
        h("h3", {}, "Approved fact-checks"),
        opts.fact_checks.length
          ? h("div", { class: "ticks" }, opts.fact_checks.map((f) => tick(f.ref, f.headline_en || f.claim, VERDICT[f.verdict] || "")))
          : h("p", { class: "muted small" }, "No approved fact-checks yet."),
        h("div", { class: "btnrow" }, saveBtn,
          h("button", { class: "btn ghost small", type: "button", onclick: () => { picker.replaceChildren(); choose.hidden = false; } }, "Cancel")));
    }

    return h("section", { class: "card" },
      h("h2", {}, "Source material"),
      lead.linked_reports.length || lead.linked_fact_checks.length
        ? h("ul", { class: "minilist" },
          lead.linked_reports.map((r) => h("li", {},
            h("div", {}, h("a", { href: "#/reports/" + encodeURIComponent(r.ref) }, r.ref),
              h("div", { class: "muted small" }, [r.county, r.place, CATEGORY[r.category] || ""].filter(Boolean).join(" · "))),
            statusPill(r.status))),
          lead.linked_fact_checks.map((f) => h("li", {},
            h("div", {}, h("a", { href: "#/factchecks/" + encodeURIComponent(f.ref) }, f.ref),
              h("div", { class: "muted small" }, f.headline_en || f.claim)),
            verdictPill(f.verdict))))
        : h("p", { class: "muted" }, "Nothing ticked yet."),
      choose, picker);
  }

  function photoCard(lead) {
    if (!lead.photo_options.length && !lead.photo) return null;
    const draft = lead.status === "draft";
    const preview = h("div", { class: "photos" });
    const show = (p) => {
      if (!p) { preview.replaceChildren(); return; }
      const img = h("img", { alt: "Photo " + (p.position + 1) + " from " + p.report_ref });
      api(p.url, { raw: true }).then((r) => r.blob()).then((b) => { const u = URL.createObjectURL(b); objectUrls.push(u); img.src = u; })
        .catch(() => img.replaceWith(h("span", { class: "muted small" }, "Photo couldn't load")));
      preview.replaceChildren(h("div", { class: "photo" }, h("button", { type: "button", onclick: () => openViewer(img.src), "aria-label": "Open photo larger" }, img)));
    };
    show(lead.photo);
    if (!draft) {
      return h("section", { class: "card" }, h("h2", {}, "Photo flagged"), preview,
        lead.photo_note ? h("p", {}, lead.photo_note) : null);
    }
    const choice = h("select", { id: "l-photo" }, h("option", { value: "" }, "No photo"),
      lead.photo_options.map((p) => h("option", { value: p.id, selected: lead.photo && lead.photo.id === p.id }, "Photo " + (p.position + 1) + " from " + p.report_ref)));
    choice.addEventListener("change", () => show(lead.photo_options.find((p) => p.id === choice.value)));
    const note = h("textarea", { id: "l-pnote", rows: "2", maxlength: "1000", placeholder: "What it shows, and why it's useful" }, lead.photo_note || "");
    const save = h("button", { class: "btn small", type: "button" }, "Save photo");
    save.addEventListener("click", async () => {
      save.disabled = true;
      try { await saveFirst(); } catch (e) { if (e.status !== 401) toast(e.message, true); save.disabled = false; return; }
      if (!(await act(() => api(path, { method: "PATCH", body: { photo_id: choice.value, photo_note: note.value } }), "Photo saved"))) save.disabled = false;
    });
    return h("section", { class: "card stackform" }, h("h2", {}, "Photo to flag"),
      h("p", { class: "note-box" }, "Check for faces, names and house numbers. The newsroom must get the sender's permission before using it."),
      h("label", { class: "field", for: "l-photo" }, "Photo", choice), preview,
      h("label", { class: "field", for: "l-pnote" }, "Note for the newsroom", note),
      h("div", { class: "btnrow" }, save));
  }

  function historyCard(lead) {
    return h("section", { class: "card" }, h("h2", {}, "History"),
      h("ul", { class: "notes" }, lead.history.map((e) => h("li", {},
        h("div", { class: "meta" }, fullDate(e.at)),
        h("div", { class: "body" }, e.actor + " " + (LEAD_HISTORY[e.action] || e.action) +
          (e.details.added && e.details.added.length ? ": added " + e.details.added.join(", ") : "") +
          (e.details.removed && e.details.removed.length ? (e.details.added && e.details.added.length ? "; " : ": ") + "removed " + e.details.removed.join(", ") : "") +
          (e.details.fields && e.details.fields.length ? " (" + e.details.fields.join(", ").replace(/_/g, " ") + ")" : ""))))));
  }
}

/* ---------- Dashboard ---------- */

const STAGE_ORDER = ["new", "verifying", "sent_to_review", "confirmed", "not_confirmed", "false_alarm", "rejected"];

/** Horizontal bars for a small breakdown: one hue, value written at the end, so colour is never needed to read it. */
function barList(entries, { label = (k) => k, colour = "var(--blue)", empty = "Nothing yet." } = {}) {
  const rows = entries.filter(([, n]) => n > 0);
  if (!rows.length) return h("p", { class: "muted small" }, empty);
  const max = Math.max(...rows.map(([, n]) => n));
  const total = rows.reduce((s, [, n]) => s + n, 0);
  return h("ul", { class: "bars" }, rows.map(([k, n]) => h("li", { title: `${label(k)}: ${n} (${Math.round((n / total) * 100)}%)` },
    h("span", { class: "bl" }, label(k)),
    h("span", { class: "bt" }, h("i", { style: `width:${Math.max(2, (n / max) * 100)}%;background:${colour}` })),
    h("b", {}, String(n)))));
}

/** Claim reports per day: thin columns on a recessive grid, a tooltip on each day. */
function dayChart(days) {
  const W = 420, H = 150, L = 24, B = 20, T = 8;
  const max = Math.max(1, ...days.map((d) => d.count));
  const top = max <= 4 ? max : Math.ceil(max / 4) * 4;
  const step = (W - L) / days.length;
  const y = (v) => H - B - (v / top) * (H - B - T);
  const fmt = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString("en-KE", { day: "numeric", month: "short", timeZone: "Africa/Nairobi" });
  const ticks = top <= 4 ? Array.from({ length: top + 1 }, (_, i) => i) : [0, top / 4, top / 2, (3 * top) / 4, top];
  const tip = h("div", { class: "charttip", hidden: true });
  const chart = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `Claim reports per day for the last 30 days. Highest: ${max} in one day.` },
    ticks.map((t) => [
      svg("line", { x1: L, x2: W, y1: y(t), y2: y(t), class: t ? "grid" : "base" }),
      svg("text", { x: L - 6, y: y(t) + 4, "text-anchor": "end", class: "axis" }, String(t))]).flat(),
    days.map((d, i) => {
      const x = L + i * step;
      const bar = d.count ? svg("rect", { x: x + step * 0.2, y: y(d.count), width: step * 0.6, height: y(0) - y(d.count), rx: 2, class: "col" }) : null;
      const hit = svg("rect", { x, y: T, width: step, height: H - B - T, class: "hit", tabindex: "0",
        "aria-label": `${fmt(d.date)}: ${d.count}`,
        onmouseenter: () => show(i), onfocus: () => show(i), onmouseleave: hide, onblur: hide });
      return [bar, hit];
    }).flat(),
    [0, 14, 29].map((i) => svg("text", { x: L + i * step + step / 2, y: H - 6, "text-anchor": i === 0 ? "start" : i === 29 ? "end" : "middle", class: "axis" },
      i === 29 ? "Today" : fmt(days[i].date))));
  function show(i) {
    const d = days[i];
    tip.textContent = `${fmt(d.date)}: ${d.count} claim report${d.count === 1 ? "" : "s"}`;
    tip.style.left = ((L + i * step + step / 2) / W) * 100 + "%";
    tip.hidden = false;
  }
  function hide() { tip.hidden = true; }
  return h("div", { class: "daychart" }, chart, tip);
}

async function renderDashboard(view, params) {
  document.title = "Dashboard · Kweli Afya desk";
  const topic = TOPIC[params.get("topic")] ? params.get("topic") : "";
  const topicSel = h("select", { id: "d-topic", onchange: (e) => { location.hash = "#/dashboard" + (e.target.value ? "?topic=" + e.target.value : ""); } },
    h("option", { value: "" }, "All topics"), Object.entries(TOPIC).map(([v, t]) => h("option", { value: v, selected: topic === v }, t)));
  view.replaceChildren(h("div", { class: "empty" }, "Loading the dashboard…"));

  let d, alerts;
  try {
    [d, alerts] = await Promise.all([
      api("/v1/desk/dashboard" + (topic ? "?topic=" + topic : "")),
      api("/v1/desk/alerts?limit=5")
    ]);
  } catch (e) {
    if (e.status !== 401) view.replaceChildren(h("div", { class: "empty" }, h("p", { class: "error" }, e.message)));
    return;
  }

  const change = d.claims_7d - d.claims_prev_7d;
  const changeText = d.claims_prev_7d === 0 && d.claims_7d === 0 ? "None in the last two weeks"
    : (change > 0 ? "▲ " + change + " more" : change < 0 ? "▼ " + -change + " fewer" : "Same") + " than the week before (" + d.claims_prev_7d + ")";
  const tile = (href, value, label, sub, cls = "") => h(href ? "a" : "div", { class: "tile " + cls, href: href || null },
    h("b", {}, value), h("span", {}, label), sub ? h("small", {}, sub) : null);
  const sev = d.alerts_by_severity;
  const topicNote = topic ? " about " + TOPIC[topic].toLowerCase() : "";

  const tiles = h("div", { class: "tiles" },
    tile("#/alerts", String(d.active_alerts), "Active alerts",
      d.active_alerts ? ["high", "medium", "low"].filter((s) => sev[s]).map((s) => sev[s] + " " + s).join(" · ") : "None right now",
      sev.high ? "hot" : ""),
    tile("#/reports?kind=claim", String(d.claims_7d), "Claim reports, last 7 days" + topicNote, changeText),
    tile("#/reports?kind=claim", String(d.claims_awaiting_verdict), "Claims awaiting a verdict" + topicNote, "Open, with no approved fact-check"),
    tile("#/factchecks?status=approved", String(d.fact_checks_approved), "Approved fact-checks", d.fact_checks_in_progress + " in progress"),
    tile(null, d.median_days_to_verdict === null ? "–" : String(d.median_days_to_verdict), "Median days to a verdict",
      d.verdict_sample ? "From first report to approval, " + d.verdict_sample + " fact-check" + (d.verdict_sample === 1 ? "" : "s") : "No approved fact-checks with reports yet"),
    topic ? null : tile("#/leads", String(d.story_leads_draft), "Story leads in draft", d.story_leads_sent_30d + " sent to the newsroom in 30 days"));

  const alertList = h("section", { class: "card" }, h("div", { class: "pagehead" }, h("h2", {}, "Active alerts"), h("a", { href: "#/alerts" }, "All alerts")),
    alerts.length
      ? h("ul", { class: "minilist" }, alerts.map((a) => h("li", {},
        h("div", {}, h("a", { href: "#/alerts/" + encodeURIComponent(a.ref) }, alertTitle(a)),
          h("div", { class: "muted small" }, alertFigures(a) + " · latest " + ago(a.last_report_at))),
        severityPill(a.severity))))
      : h("p", { class: "muted" }, "No active alerts."));

  const trending = h("section", { class: "card" }, h("h2", {}, "Trending claims"),
    h("p", { class: "muted small" }, "Fact-checks by the number of claim reports linked to them this week, against last week." +
      (d.unlinked_claims_7d ? " " + d.unlinked_claims_7d + " claim report" + (d.unlinked_claims_7d === 1 ? " this week isn't" : "s this week aren't") + " linked to a fact-check yet." : "")),
    d.trending.length
      ? h("table", { class: "trend" },
        h("thead", {}, h("tr", {}, h("th", {}, "Claim"), h("th", {}, "Verdict"), h("th", { class: "num" }, "This week"), h("th", { class: "num" }, "Last week"))),
        h("tbody", {}, d.trending.map((t) => h("tr", {},
          h("td", {}, h("a", { href: "#/factchecks/" + encodeURIComponent(t.ref) }, t.headline_en || t.claim), h("div", { class: "muted small" }, t.ref + " · " + (TOPIC[t.topic] || t.topic))),
          h("td", {}, t.status === "approved" ? verdictPill(t.verdict) : fcStatusPill(t.status)),
          h("td", { class: "num" }, h("b", {}, String(t.this_week)), t.this_week > t.last_week ? h("span", { class: "up", title: "Up on last week" }, " ▲") : null),
          h("td", { class: "num" }, String(t.last_week))))))
      : h("p", { class: "muted" }, "No claim reports linked to fact-checks in the last two weeks."));

  const progress = h("section", { class: "card" }, h("h2", {}, "Verification progress"),
    h("div", { class: "three-col" },
      h("div", {}, h("h3", {}, "Claim reports by stage, 30 days"),
        barList(STAGE_ORDER.map((s) => [s, d.claim_stages[s] || 0]), { label: (k) => STATUS[k] || k, empty: "No claim reports in 30 days." })),
      h("div", {}, h("h3", {}, "Verdicts of approved fact-checks"),
        barList(Object.keys(VERDICT).map((v) => [v, d.verdicts[v] || 0]), { label: (k) => VERDICT[k] || k, colour: "var(--sky-dark)", empty: "No approved fact-checks yet." })),
      h("div", {}, h("h3", {}, "Where people saw the claims, 30 days"),
        barList(Object.entries(d.channels).sort((a, b) => b[1] - a[1]), { label: (k) => CHANNEL[k] || (k === "unknown" ? "Not given" : k), colour: "var(--leaf-dark)", empty: "No claim reports in 30 days." }))));

  const mapBox = h("section", { class: "card dashmap" });
  view.replaceChildren(
    h("div", { class: "pagehead" },
      h("div", {}, h("h1", {}, "Dashboard"), h("p", { class: "muted small" }, "How reports, alerts and fact-checks stand right now. Times are Nairobi time.")),
      h("label", { class: "field", for: "d-topic" }, "Claim topic", topicSel)),
    topic ? h("p", { class: "note-box" }, "Claim figures count only claim reports linked to a fact-check about " + TOPIC[topic].toLowerCase() +
      ". Alerts and the map aren't filtered.") : "",
    tiles,
    h("div", { class: "dashgrid" },
      h("section", { class: "card" }, h("h2", {}, "Claim reports per day" + topicNote), h("p", { class: "muted small" }, "Last 30 days"), dayChart(d.claims_per_day)),
      alertList),
    mapBox,
    h("div", { class: "dashgrid" }, trending, progress));
  renderMap(mapBox, new URLSearchParams(), { embedded: true });
}

/* ---------- County map ---------- */

/** The county map. With embedded: true it draws inside a dashboard section and leaves the address alone. */
async function renderMap(view, params, { embedded = false } = {}) {
  if (!embedded) document.title = "County map · Kweli Afya desk";
  const layer = params.get("layer") === "claims" ? "claims" : "incidents";
  let selected = params.get("county") || "";
  view.replaceChildren(h("div", { class: "empty" }, "Loading the map…"));

  let rows;
  try {
    rows = await api("/v1/desk/counties/summary");
  } catch (e) {
    if (e.status !== 401) view.replaceChildren(h("div", { class: "empty" }, h("p", { class: "error" }, e.message)));
    return;
  }
  const byName = Object.fromEntries(rows.map((r) => [r.county, r]));
  const key = layer === "claims" ? "claims_30d" : "incidents_72h";
  const unit = layer === "claims" ? "claim reports in the last 30 days" : "incident reports in the last 72 hours";
  const colour = layer === "claims" ? "#06add0" : "#b42318";
  const max = Math.max(1, ...rows.map((r) => r[key]));
  const level = (v) => (v ? Math.max(1, Math.min(4, Math.ceil(Math.sqrt(v / max) * 4))) : 0);
  const PCT = [0, 22, 45, 70, 100];
  const fill = (v) => (level(v) ? `color-mix(in srgb, ${colour} ${PCT[level(v)]}%, #ffffff)` : "#eef3f8");

  const setHash = (changes) => {
    if (embedded) return;
    const q = new URLSearchParams({ layer, county: selected, ...changes });
    for (const [k, v] of [...q]) if (!v) q.delete(k);
    history.replaceState(null, "", "#/map?" + q);
  };

  const panel = h("aside", { class: "side" });
  const selPath = svg("path", { class: "sel", d: "" });
  const top3 = rows.filter((r) => r[key] > 0).sort((a, b) => b[key] - a[key]).slice(0, 3).map((r) => r.county);

  const map = svg("svg", { viewBox: "0 -20 410 515", role: "img",
    "aria-label": "Map of Kenya's 47 counties shaded by " + unit },
    Object.entries(COUNTY_SHAPES).map(([name, g]) => {
      const n = byName[name] ? byName[name][key] : 0;
      return svg("path", { class: "cty", d: g.d, style: "fill:" + fill(n), tabindex: "0",
        "aria-label": `${name}: ${n}`, onclick: () => choose(name),
        onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(name); } } },
      svg("title", {}, `${name}: ${n}`));
    }),
    // Counties with an active alert are outlined in the colour of their most serious alert.
    // A white halo underneath keeps the outline visible on any shading.
    rows.filter((r) => r.alert_severity && COUNTY_SHAPES[r.county]).flatMap((r) => [
      svg("path", { class: "alerthalo", d: COUNTY_SHAPES[r.county].d }),
      svg("path", { class: "alertline sev-" + r.alert_severity, d: COUNTY_SHAPES[r.county].d })]),
    selPath,
    top3.map((name) => svg("text", { x: COUNTY_SHAPES[name].cx, y: COUNTY_SHAPES[name].cy + 3, "text-anchor": "middle" }, name)));

  const legendBins = [h("span", {}, h("i", { style: "background:#eef3f8" }), "0")];
  for (let l = 1; l <= 4; l++) {
    let lo = 0, hi = 0;
    for (let v = 1; v <= max; v++) if (level(v) === l) { if (!lo) lo = v; hi = v; }
    if (lo) legendBins.push(h("span", {}, h("i", { style: `background:color-mix(in srgb, ${colour} ${PCT[l]}%, #ffffff)` }), lo === hi ? String(hi) : `${lo}–${hi}`));
  }

  function choose(name) {
    selected = name;
    selPath.setAttribute("d", name && COUNTY_SHAPES[name] ? COUNTY_SHAPES[name].d : "");
    setHash({ county: name });
    drawPanel();
  }

  function drawPanel() {
    if (!selected || !byName[selected]) {
      const ranked = [...rows].sort((a, b) => b[key] - a[key] || a.county.localeCompare(b.county));
      panel.replaceChildren(h("section", { class: "card" },
        h("h2", {}, "Counties"),
        h("p", { class: "muted small" }, "Choose a county on the map or from this list."),
        h("ul", { class: "countylist" }, ranked.map((r) => h("li", {},
          h("button", { type: "button", onclick: () => choose(r.county) }, h("span", {}, r.county), h("b", {}, String(r[key]))))))));
      return;
    }
    const c = byName[selected];
    panel.replaceChildren(h("section", { class: "card" },
      h("div", { class: "pagehead" }, h("h2", {}, c.county),
        h("button", { class: "btn ghost small", type: "button", onclick: () => choose("") }, "All counties")),
      h("div", { class: "stat" },
        h("div", {}, h("b", {}, String(c.incidents_72h)), h("span", {}, "incident reports, 72 hours")),
        h("div", {}, h("b", {}, String(c.claims_30d)), h("span", {}, "claim reports, 30 days"))),
      c.active_alerts
        ? h("a", { class: "card alertlink sev-" + c.alert_severity, href: "#/alerts?county=" + encodeURIComponent(c.county) },
          h("b", {}, c.active_alerts + (c.active_alerts === 1 ? " active alert" : " active alerts")), severityPill(c.alert_severity))
        : null,
      h("a", { class: "btn", href: inboxHash([["county", c.county]]) }, "See reports from " + c.county),
      h("a", { class: "btn ghost", href: inboxHash([["county", c.county], ["status", "new"]]) }, "Only new ones")));
  }

  const layerChip = (name, label) => embedded
    ? h("button", { type: "button", class: "chip", "aria-pressed": String(layer === name),
      onclick: () => renderMap(view, new URLSearchParams({ layer: name, county: selected }), { embedded }) }, label)
    : h("a", { class: "chip", href: "#/map?layer=" + name + (selected ? "&county=" + encodeURIComponent(selected) : ""), "aria-pressed": String(layer === name) }, label);
  view.replaceChildren(
    h("div", { class: "pagehead" },
      h("div", {}, h(embedded ? "h2" : "h1", {}, "County map"), h("p", { class: "muted small" }, "Shaded by " + unit + ".")),
      h("div", { class: "counts", role: "group", "aria-label": "Map layer" },
        layerChip("incidents", "Incidents, 72 h"), layerChip("claims", "Claims, 30 days"))),
    h("div", { class: "mapwrap" },
      h("section", { class: "card map" }, map, h("div", { class: "legend" }, ...legendBins),
        rows.some((r) => r.alert_severity)
          ? h("div", { class: "legend" }, h("span", {}, "Active alert:"),
            ["high", "medium", "low"].map((s) => h("span", {}, h("i", { class: "ring sev-" + s }), SEVERITY[s])))
          : null,
        h("p", { class: "muted small" }, "County boundaries: geoBoundaries (public domain), from RCMRD data.")),
      panel));
  choose(selected);
}

/* ---------- Start ---------- */

$("#sign-out").addEventListener("click", async () => {
  try { await api("/v1/auth/logout", { method: "POST" }); } catch { /* signed out here anyway */ }
  signOut();
});
window.addEventListener("hashchange", route);
route();
