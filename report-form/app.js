/* Kweli Afya report form: behaviour. No build step, no dependencies. */
(function () {
  "use strict";

  var CFG = window.KWELI_CONFIG || {};
  var I18N = window.KWELI_I18N;
  var COUNTIES = window.KWELI_COUNTIES;
  var CATEGORIES = ["illness", "water", "deaths", "animals", "facility", "other"];
  var STARTED = ["today", "days", "week"];
  var CHANNELS = ["whatsapp", "facebook", "tiktok", "x", "radio", "community", "other"];

  var params = new URLSearchParams(location.search);
  var state = {
    lang: params.get("lang") === "sw" ? "sw" : "en",
    photos: [],            // { name, data (base64 JPEG, no prefix), width, height, takenAt, url }
    openedAt: Date.now(),
    sending: false
  };
  var embedded = params.get("embed") === "1" || window.self !== window.top;
  if (embedded) document.documentElement.classList.add("kw-embed");

  var $ = function (sel) { return document.querySelector(sel); };
  var t = function (key) { return (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || ""; };
  var form = $("#kw-form");

  /* ---------- language ---------- */
  function fillSelect(sel, keys, labels, withChoose) {
    var current = sel.value;
    sel.innerHTML = "";
    if (withChoose) sel.appendChild(new Option(t("choose"), ""));
    keys.forEach(function (k) { sel.appendChild(new Option(labels ? labels[k] : k, k)); });
    if (current) sel.value = current;
  }
  function applyLang() {
    document.documentElement.lang = state.lang;
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      var key = el.getAttribute("data-i18n");
      if (key === "photosHint" && sendsMetadata()) key = "photosHintMeta"; // be honest about what is kept
      el.textContent = t(key);
    });
    document.querySelectorAll("[data-lang]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-lang") === state.lang)); });
    var L = I18N[state.lang];
    fillSelect($("#kw-category"), CATEGORIES, L.cats, false);
    fillSelect($("#kw-started"), STARTED, L.started, false);
    fillSelect($("#kw-channel"), CHANNELS, L.channels, false);
    fillSelect($("#kw-county"), COUNTIES, null, true);
    applyType();
    renderThumbs();
  }

  /* ---------- report type ---------- */
  function currentType() { var c = form.querySelector("input[name=type]:checked"); return c ? c.value : "incident"; }
  function applyType() {
    var type = currentType();
    document.querySelectorAll("[data-only]").forEach(function (el) { el.hidden = el.getAttribute("data-only") !== type; });
    $("#kw-text-label").textContent = t(type === "incident" ? "iWhat" : "cWhat");
    $("#kw-text-hint").textContent = t(type === "incident" ? "iWhatHint" : "cWhatHint");
  }

  /* ---------- photos: resized and re-encoded in the browser, so the picture itself carries no metadata ---------- */
  function loadImage(file) {
    return new Promise(function (resolve, reject) {
      var url = URL.createObjectURL(file);
      var img = new Image();
      img.onload = function () { resolve({ img: img, url: url }); };
      img.onerror = function () { URL.revokeObjectURL(url); reject(new Error("decode")); };
      img.src = url;
    });
  }
  /* ---------- photo metadata: copied before the photo is shrunk, so the desk can check it ----------
     Only the metadata sections are copied (EXIF incl. GPS, XMP, IPTC, Content Credentials), never the
     picture, so it costs little data. JPEG and PNG only. Sent to the Kweli Afya API only. */
  var META_MAX = 700 * 1024;
  function sendsMetadata() { return !/script\.google\.com/.test(CFG.endpoint || ""); }
  function readBytes(blob) {
    if (blob.arrayBuffer) return blob.arrayBuffer().then(function (b) { return new Uint8Array(b); });
    return new Promise(function (resolve, reject) {
      var fr = new FileReader();
      fr.onload = function () { resolve(new Uint8Array(fr.result)); };
      fr.onerror = reject;
      fr.readAsArrayBuffer(blob);
    });
  }
  function joinParts(parts) {
    var size = parts.reduce(function (n, p) { return n + p.length; }, 0);
    var out = new Uint8Array(size), at = 0;
    parts.forEach(function (p) { out.set(p, at); at += p.length; });
    return out;
  }
  function jpegMeta(b) {
    var parts = [new Uint8Array([0xFF, 0xD8])], size = 2, pos = 2;
    while (pos + 4 <= b.length && b[pos] === 0xFF) {
      var m = b[pos + 1];
      if (m === 0xFF) { pos++; continue; }
      if (m === 0xD9 || m === 0xDA) break; // end, or start of the picture data
      if ((m >= 0xD0 && m <= 0xD7) || m === 0x01) { pos += 2; continue; }
      var end = pos + 2 + ((b[pos + 2] << 8) | b[pos + 3]);
      if (end > b.length) break;
      var keep = (m >= 0xE0 && m <= 0xEF) || m === 0xFE; // APP0-15 (EXIF, XMP, ICC, IPTC, C2PA) and comments
      if (keep && size + (end - pos) <= META_MAX) { parts.push(b.subarray(pos, end)); size += end - pos; }
      pos = end;
    }
    parts.push(new Uint8Array([0xFF, 0xD9]));
    return parts.length > 2 ? joinParts(parts) : null;
  }
  function pngMeta(b) {
    var keepTypes = { IHDR: 1, eXIf: 1, iTXt: 1, tEXt: 1, zTXt: 1, tIME: 1, caBX: 1, IEND: 1 };
    var parts = [b.subarray(0, 8)], size = 8, pos = 8, found = false;
    while (pos + 12 <= b.length) {
      var len = ((b[pos] << 24) | (b[pos + 1] << 16) | (b[pos + 2] << 8) | b[pos + 3]) >>> 0;
      var type = String.fromCharCode(b[pos + 4], b[pos + 5], b[pos + 6], b[pos + 7]);
      var end = pos + 12 + len;
      if (end > b.length) break;
      if (keepTypes[type] && size + (end - pos) <= META_MAX) {
        parts.push(b.subarray(pos, end)); size += end - pos;
        if (type !== "IHDR" && type !== "IEND") found = true;
      }
      if (type === "IEND") break;
      pos = end;
    }
    return found ? joinParts(parts) : null;
  }
  function toBase64(bytes) {
    var s = "";
    for (var i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }
  function photoMetadata(file) {
    if (!sendsMetadata()) return Promise.resolve(null);
    return readBytes(file).then(function (b) {
      var meta = null;
      if (b[0] === 0xFF && b[1] === 0xD8) meta = jpegMeta(b);
      else if (b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4E && b[3] === 0x47) meta = pngMeta(b);
      return meta ? toBase64(meta) : null;
    }).catch(function () { return null; }); // never block a report over metadata
  }

  function processPhoto(file) {
    return Promise.all([photoMetadata(file), shrinkPhoto(file)]).then(function (r) {
      if (r[0]) r[1].meta = r[0];
      return r[1];
    });
  }
  function shrinkPhoto(file) {
    return loadImage(file).then(function (r) {
      var w = r.img.naturalWidth, h = r.img.naturalHeight;
      var edge = CFG.maxPhotoEdge || 1600;
      var scale = Math.min(1, edge / Math.max(w, h));
      var cw = Math.max(1, Math.round(w * scale)), ch = Math.max(1, Math.round(h * scale));
      var canvas = document.createElement("canvas");
      canvas.width = cw; canvas.height = ch;
      canvas.getContext("2d").drawImage(r.img, 0, 0, cw, ch);
      URL.revokeObjectURL(r.url);
      var dataUrl = canvas.toDataURL("image/jpeg", CFG.photoQuality || 0.82);
      return {
        name: (file.name || "photo").replace(/[^\w.\- ]+/g, "_").slice(0, 80),
        data: dataUrl.split(",")[1],
        url: dataUrl,
        width: cw,
        height: ch,
        takenAt: file.lastModified ? new Date(file.lastModified).toISOString() : null
      };
    });
  }
  function addFiles(fileList) {
    var files = Array.prototype.slice.call(fileList || []);
    var room = (CFG.maxPhotos || 3) - state.photos.length;
    if (files.length > room) showError(t("photoLimit"));
    files.slice(0, Math.max(0, room)).reduce(function (p, file) {
      return p.then(function () {
        if (!/^image\//.test(file.type || "") && !/\.(jpe?g|png|webp|gif|heic|heif)$/i.test(file.name || "")) { showError(t("photoBad")); return; }
        return processPhoto(file).then(function (photo) { state.photos.push(photo); renderThumbs(); }, function () { showError(t("photoBad")); });
      });
    }, Promise.resolve());
  }
  function renderThumbs() {
    var ul = $("#kw-thumbs");
    ul.innerHTML = "";
    state.photos.forEach(function (p, i) {
      var li = document.createElement("li");
      var img = document.createElement("img");
      img.src = p.url; img.alt = p.name;
      var btn = document.createElement("button");
      btn.type = "button"; btn.textContent = "×";
      btn.setAttribute("aria-label", t("remove") + " " + p.name);
      btn.addEventListener("click", function () { state.photos.splice(i, 1); renderThumbs(); });
      li.appendChild(img); li.appendChild(btn); ul.appendChild(li);
    });
    reportHeight();
  }

  /* ---------- errors ---------- */
  function showError(msg, focusEl) {
    var el = $("#kw-error");
    el.textContent = msg; el.hidden = false;
    if (focusEl) focusEl.focus();
    reportHeight();
  }
  function clearError() { $("#kw-error").hidden = true; }

  /* ---------- submit ---------- */
  function makeLocalRef(type) {
    var d = new Date();
    var ymd = String(d.getFullYear()).slice(2) + String(d.getMonth() + 1).padStart(2, "0") + String(d.getDate()).padStart(2, "0");
    var chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789", s = "";
    for (var i = 0; i < 4; i++) s += chars[Math.floor(Math.random() * chars.length)];
    return (type === "incident" ? "IN-" : "KA-") + ymd + "-" + s;
  }
  function buildPayload() {
    var type = currentType();
    var p = {
      v: 1,
      type: type,
      lang: state.lang,
      text: $("#kw-text").value.trim(),
      county: $("#kw-county").value,
      contact: $("#kw-contact").value.trim(),
      consent: $("#kw-consent").checked,
      photos: state.photos.map(function (x) { return { name: x.name, mime: "image/jpeg", data: x.data, width: x.width, height: x.height, takenAt: x.takenAt, meta: x.meta || undefined }; }),
      meta: {
        hp: $("#kw-website").value,
        elapsedMs: Date.now() - state.openedAt,
        embeddedOn: document.referrer ? new URL(document.referrer).hostname : ""
      }
    };
    if (type === "incident") {
      p.category = $("#kw-category").value;
      p.place = $("#kw-place").value.trim();
      p.started = $("#kw-started").value;
      var n = parseInt($("#kw-affected").value, 10);
      p.affected = isFinite(n) && n > 0 ? Math.min(n, 1000000) : null;
    } else {
      p.channel = $("#kw-channel").value;
    }
    return p;
  }
  function validate(p) {
    if (p.text.length < 10) return showError(t("errText"), $("#kw-text")), false;
    if (!p.county) return showError(t("errCounty"), $("#kw-county")), false;
    if (!p.consent) return showError(t("errConsent"), $("#kw-consent")), false;
    return true;
  }
  function send(payload) {
    if (!CFG.endpoint) return Promise.resolve({ ok: true, ref: makeLocalRef(payload.type), demo: true });
    var ctl = "AbortController" in window ? new AbortController() : null;
    var timer = ctl ? setTimeout(function () { ctl.abort(); }, CFG.requestTimeoutMs || 60000) : null;
    // Sent as text/plain so the browser makes a simple request that Apps Script accepts without a CORS preflight.
    return fetch(CFG.endpoint, {
      method: "POST",
      body: JSON.stringify(payload),
      headers: { "Content-Type": "text/plain;charset=utf-8" },
      redirect: "follow",
      signal: ctl ? ctl.signal : undefined
    }).then(function (res) {
      if (!res.ok) throw { kind: "server" };
      return res.json().catch(function () { throw { kind: "server" }; });
    }, function () { throw { kind: "network" }; })
      .then(function (data) { if (!data || !data.ok) throw { kind: "server" }; return data; })
      .finally(function () { if (timer) clearTimeout(timer); });
  }
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (state.sending) return;
    clearError();
    var payload = buildPayload();
    if (!validate(payload)) return;
    state.sending = true;
    var btn = $("#kw-submit");
    btn.disabled = true; btn.textContent = t("sending");
    send(payload).then(function (res) {
      $("#kw-ref").textContent = res.ref || makeLocalRef(payload.type);
      $("#kw-done-msg").textContent = t(payload.type === "incident" ? "thanksIncident" : "thanksClaim");
      $("#kw-demo").hidden = !res.demo;
      $("#kw-form-view").hidden = true;
      $("#kw-done-view").hidden = false;
      $("#kw-done-view").focus();
      postToParent({ type: "kweli-afya:scroll-top" });
      postToParent({ type: "kweli-afya:submitted", reportType: payload.type });
    }, function (err) {
      showError(t(err && err.kind === "network" ? "errNetwork" : "errServer"));
    }).finally(function () {
      state.sending = false; btn.disabled = false; btn.textContent = t("submit");
      reportHeight();
    });
  });
  $("#kw-again").addEventListener("click", function () {
    form.reset();
    state.photos = []; state.openedAt = Date.now();
    applyLang();
    $("#kw-done-view").hidden = true;
    $("#kw-form-view").hidden = false;
    $("#kw-text").focus();
    postToParent({ type: "kweli-afya:scroll-top" });
  });

  /* ---------- wiring ---------- */
  form.addEventListener("change", function (e) {
    if (e.target.name === "type") { applyType(); reportHeight(); }
  });
  ["#kw-camera", "#kw-files"].forEach(function (sel) {
    $(sel).addEventListener("change", function (e) { clearError(); addFiles(e.target.files); e.target.value = ""; });
  });
  document.querySelectorAll("[data-lang]").forEach(function (b) {
    b.addEventListener("click", function () { state.lang = b.getAttribute("data-lang"); applyLang(); });
  });

  /* ---------- tell the host page our height, so the frame fits without scrollbars ---------- */
  function postToParent(msg) {
    if (!embedded || !window.parent) return;
    try { window.parent.postMessage(msg, CFG.parentOrigin || "*"); } catch (e) { /* host origin mismatch: ignore */ }
  }
  var lastH = 0;
  function reportHeight() {
    // Measure the content itself: the document's scroll height never drops below the frame's
    // current height, so the frame could grow but never shrink.
    var h = Math.ceil(document.body.getBoundingClientRect().height);
    if (Math.abs(h - lastH) > 2) { lastH = h; postToParent({ type: "kweli-afya:height", height: h }); }
  }
  if ("ResizeObserver" in window) new ResizeObserver(reportHeight).observe(document.body);
  window.addEventListener("load", reportHeight);

  applyLang();
})();
