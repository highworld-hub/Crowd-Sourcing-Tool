/*
 * Kweli Afya desk app (first version).
 *
 * Screens: sign in, report inbox, one report, county map.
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
const STARTED = { today: "Today", days: "In the last few days", week: "More than a week ago" };
const LANG = { en: "English", sw: "Kiswahili" };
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
  for (const c of children.flat()) {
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

  if (!session.token) {
    $("#top").hidden = true;
    return renderSignIn(view);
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
  $("#who-label").textContent = session.me.label;

  const section = parts[0] === "map" ? "map" : "reports";
  document.querySelectorAll("[data-nav]").forEach((a) => {
    a.toggleAttribute("aria-current", a.dataset.nav === section);
    if (a.dataset.nav === section) a.setAttribute("aria-current", "page");
  });

  if (parts[0] === "reports" && parts[1]) return renderReport(view, decodeURIComponent(parts[1]));
  if (parts[0] === "map") return renderMap(view, params);
  if (parts[0] === "login") { location.hash = "#/reports"; return; }
  return renderInbox(view, params);
}

/* ---------- Sign in ---------- */

function renderSignIn(view) {
  document.title = "Sign in · Kweli Afya desk";
  const input = h("input", {
    type: "password", id: "code", autocomplete: "current-password", required: true,
    spellcheck: "false", "aria-describedby": "code-help"
  });
  const err = h("p", { class: "error", role: "alert", hidden: true });
  const btn = h("button", { class: "btn", type: "submit" }, "Sign in");
  const form = h("form", { class: "card", novalidate: true },
    h("h1", {}, "Verification desk"),
    h("p", { class: "muted" }, "For Willow Health Media staff only."),
    h("label", { class: "field", for: "code" }, "Your desk access code", input),
    h("p", { id: "code-help", class: "muted small" },
      "Each person has their own code. Don't share it. You'll stay signed in until you close this tab."),
    err, btn);

  form.addEventListener("submit", async (ev) => {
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
  input.focus();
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
          r.kind === "claim" && r.channel ? " · via " + (CHANNEL[r.channel] || r.channel) : ""),
        h("div", { class: "text" }, r.text_preview)),
      h("div", { class: "side" },
        h("div", {}, kindPill(r.kind), " ", statusPill(r.status)),
        h("div", {}, [r.photos ? r.photos + (r.photos === 1 ? " photo" : " photos") : "",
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
      h("section", { class: "card" }, h("h2", {}, "Photos"),
        h("p", { class: "muted small" }, "Location data and camera details were removed when the photo was received. Photos shown here are logged with your name."),
        photos));

    view.replaceChildren(
      h("a", { class: "back", href: "#/reports" }, "← All reports"),
      h("div", { class: "detail" }, main, h("aside", { class: "side" }, workCard(r), contactCard(r), notesCard(r))));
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
        (a.file_date ? " · taken " + nairobiTime.format(new Date(a.file_date)) : "")),
      a.seen_before.length
        ? h("div", { class: "seen" }, "Same picture seen in: ",
          a.seen_before.map((ref, i) => [i ? ", " : "", h("a", { href: "#/reports/" + encodeURIComponent(ref) }, ref)]))
        : null);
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

/* ---------- County map ---------- */

async function renderMap(view, params) {
  document.title = "County map · Kweli Afya desk";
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
      h("a", { class: "btn", href: inboxHash([["county", c.county]]) }, "See reports from " + c.county),
      h("a", { class: "btn ghost", href: inboxHash([["county", c.county], ["status", "new"]]) }, "Only new ones")));
  }

  view.replaceChildren(
    h("div", { class: "pagehead" },
      h("div", {}, h("h1", {}, "County map"), h("p", { class: "muted small" }, "Shaded by " + unit + ".")),
      h("div", { class: "counts", role: "group", "aria-label": "Map layer" },
        h("a", { class: "chip", href: "#/map?layer=incidents" + (selected ? "&county=" + encodeURIComponent(selected) : ""), "aria-pressed": String(layer === "incidents") }, "Incidents, 72 h"),
        h("a", { class: "chip", href: "#/map?layer=claims" + (selected ? "&county=" + encodeURIComponent(selected) : ""), "aria-pressed": String(layer === "claims") }, "Claims, 30 days"))),
    h("div", { class: "mapwrap" },
      h("section", { class: "card map" }, map, h("div", { class: "legend" }, ...legendBins),
        h("p", { class: "muted small" }, "County boundaries: geoBoundaries (public domain), from RCMRD data.")),
      panel));
  choose(selected);
}

/* ---------- Start ---------- */

$("#sign-out").addEventListener("click", () => signOut());
window.addEventListener("hashchange", route);
route();
