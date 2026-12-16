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
    video: null,           // { blob, url, source, mime, size, durationMs, recordedStart, recordedEnd, location }
    voice: null,           // a voice note: { blob, url, source, mime, size, durationMs, recordedStart, recordedEnd }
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
    document.querySelectorAll("[data-only]").forEach(function (el) {
      // Videos need the Kweli Afya API: the Google Sheet intake can't take them.
      el.hidden = el.getAttribute("data-only") !== type || (el.hasAttribute("data-needs-api") && !sendsMetadata());
    });
    document.querySelectorAll("[data-needs-api]:not([data-only])").forEach(function (el) {
      el.hidden = !sendsMetadata(); // voice notes: any report type, Kweli Afya API only
    });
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

  /* ---------- video from the scene ----------
     Best: recorded inside the form (camera opens in the page, up to 30 s, small file, start and end
     times known). Fallbacks: the phone's camera app, or choosing a video file. The video is uploaded
     after the report is saved, so a weak connection can lose the video but never the report. */
  var MAX_SECONDS = CFG.maxVideoSeconds || 30;
  var MAX_VIDEO_BYTES = CFG.maxVideoBytes || 60 * 1024 * 1024;
  var recorder = null;

  function pickMime() {
    var options = ["video/mp4;codecs=avc1,mp4a", "video/mp4", "video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"];
    for (var i = 0; i < options.length; i++) if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(options[i])) return options[i];
    return "";
  }
  function canRecordHere() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }
  function startLocation(target) {
    if (!$("#kw-share-location").checked || !navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(function (pos) {
      target.location = { lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy: pos.coords.accuracy, at: new Date(pos.timestamp).toISOString() };
    }, function () { /* refused or unavailable: the report still goes */ }, { enableHighAccuracy: true, timeout: 20000, maximumAge: 60000 });
  }

  function openRecorder() {
    clearError();
    if (!canRecordHere()) { showError(t("recNoCamera")); $("#kw-video-camera").click(); return; }
    var overlay = document.createElement("div");
    overlay.className = "kw-rec";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", t("recordVideo"));
    overlay.innerHTML = '<video class="kw-rec-view" autoplay muted playsinline></video>' +
      '<p class="kw-rec-time" aria-live="polite"></p>' +
      '<div class="kw-rec-actions"><button type="button" class="kw-btn kw-btn-solid kw-rec-go"></button>' +
      '<button type="button" class="kw-btn kw-rec-cancel"><span></span></button></div>';
    document.body.appendChild(overlay);
    var view = overlay.querySelector(".kw-rec-view"), timeEl = overlay.querySelector(".kw-rec-time");
    var go = overlay.querySelector(".kw-rec-go"), cancel = overlay.querySelector(".kw-rec-cancel");
    go.textContent = t("recStart");
    cancel.querySelector("span").textContent = t("recCancel");
    var stream = null, chunks = [], timer = null, take = null;

    function close() {
      if (timer) clearInterval(timer);
      if (recorder && recorder.state === "recording") { recorder.onstop = null; recorder.stop(); }
      if (stream) stream.getTracks().forEach(function (tr) { tr.stop(); });
      recorder = null;
      overlay.remove();
      $("#kw-record").focus();
      reportHeight();
    }
    cancel.addEventListener("click", close);

    navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 24, max: 30 } },
      audio: true
    }).then(function (s) {
      stream = s;
      view.srcObject = s;
      go.focus();
    }, function () {
      close();
      showError(t("recNoCamera"));
      $("#kw-video-camera").click();
    });

    go.addEventListener("click", function () {
      if (!stream) return;
      if (recorder && recorder.state === "recording") { recorder.stop(); return; }
      var mime = pickMime();
      chunks = [];
      take = { source: "recorded", recordedStart: new Date().toISOString() };
      startLocation(take);
      try {
        recorder = new MediaRecorder(stream, mime ? { mimeType: mime, videoBitsPerSecond: 1200000, audioBitsPerSecond: 64000 } : undefined);
      } catch (e) {
        recorder = new MediaRecorder(stream);
      }
      recorder.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
      recorder.onstop = function () {
        if (timer) clearInterval(timer);
        take.recordedEnd = new Date().toISOString();
        var type = (recorder && recorder.mimeType) || mime || "video/webm";
        var blob = new Blob(chunks, { type: type.split(";")[0] });
        take.durationMs = new Date(take.recordedEnd) - new Date(take.recordedStart);
        stream.getTracks().forEach(function (tr) { tr.stop(); });
        stream = null;
        recorder = null;
        overlay.remove();
        setVideo(blob, take);
      };
      var started = Date.now();
      recorder.start(1000);
      overlay.classList.add("kw-rec-on");
      go.textContent = t("recStop");
      timeEl.textContent = t("recording") + " 0:00 / 0:" + String(MAX_SECONDS).padStart(2, "0");
      timer = setInterval(function () {
        var s = Math.floor((Date.now() - started) / 1000);
        timeEl.textContent = t("recording") + " 0:" + String(Math.min(s, MAX_SECONDS)).padStart(2, "0") + " / 0:" + String(MAX_SECONDS).padStart(2, "0");
        if (s >= MAX_SECONDS && recorder && recorder.state === "recording") recorder.stop();
      }, 250);
    });
  }

  function setVideo(blob, info) {
    if (blob.size > MAX_VIDEO_BYTES) { showError(t("videoTooBig")); return; }
    if (state.video && state.video.url) URL.revokeObjectURL(state.video.url);
    info.blob = blob;
    info.mime = blob.type || "video/mp4";
    info.size = blob.size;
    info.url = URL.createObjectURL(blob);
    state.video = info;
    renderVideo();
  }
  function videoFromFile(file, source) {
    clearError();
    if (!file) return;
    if (!/^video\//.test(file.type || "")) { showError(t("videoBad")); return; }
    var info = { source: source };
    startLocation(info);
    // Read the length; a file that won't load as a video is refused.
    var probe = document.createElement("video");
    probe.preload = "metadata";
    probe.onloadedmetadata = function () {
      if (isFinite(probe.duration)) info.durationMs = Math.round(probe.duration * 1000);
      URL.revokeObjectURL(probe.src);
      setVideo(file, info);
    };
    probe.onerror = function () { URL.revokeObjectURL(probe.src); showError(t("videoBad")); };
    probe.src = URL.createObjectURL(file);
  }
  function renderVideo() {
    var box = $("#kw-video-chosen");
    var v = state.video;
    $("#kw-video-buttons").hidden = !!v;
    box.hidden = !v;
    box.innerHTML = "";
    if (v) {
      var player = document.createElement("video");
      player.src = v.url; player.controls = true; player.playsInline = true; player.className = "kw-video-preview";
      var label = document.createElement("p");
      label.className = "kw-hint";
      label.textContent = t("videoReady") + (v.durationMs ? " · " + Math.round(v.durationMs / 1000) + " s" : "") + " · " + (v.size / 1048576).toFixed(1) + " MB";
      var again = document.createElement("button");
      again.type = "button"; again.className = "kw-btn";
      again.innerHTML = "<span></span>";
      again.querySelector("span").textContent = v.source === "recorded" ? t("recAgain") : t("videoRemove");
      again.addEventListener("click", function () {
        URL.revokeObjectURL(v.url);
        state.video = null;
        renderVideo();
        if (v.source === "recorded") openRecorder();
      });
      box.appendChild(player); box.appendChild(label); box.appendChild(again);
    }
    reportHeight();
  }

  /** After the report is saved: upload the video with its one-time token, showing progress. */
  /* ---------- voice note ---------- */
  var MAX_VOICE_SECONDS = CFG.maxVoiceSeconds || 60;

  function openVoiceRecorder() {
    clearError();
    if (!canRecordHere()) { showError(t("voiceNoMic")); return; }
    var overlay = document.createElement("div");
    overlay.className = "kw-rec kw-rec-voice";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", t("recordVoice"));
    overlay.innerHTML = '<div class="kw-mic" aria-hidden="true"></div><p class="kw-rec-time" aria-live="polite"></p>' +
      '<div class="kw-rec-actions"><button type="button" class="kw-btn kw-btn-solid kw-rec-go"></button>' +
      '<button type="button" class="kw-btn kw-rec-cancel"><span></span></button></div>';
    document.body.appendChild(overlay);
    var timeEl = overlay.querySelector(".kw-rec-time"), go = overlay.querySelector(".kw-rec-go");
    var cancel = overlay.querySelector(".kw-rec-cancel");
    go.textContent = t("recStart");
    cancel.querySelector("span").textContent = t("recCancel");
    var stream = null, rec = null, chunks = [], timer = null, take = null;

    function close() {
      if (timer) clearInterval(timer);
      if (rec && rec.state === "recording") { rec.onstop = null; rec.stop(); }
      if (stream) stream.getTracks().forEach(function (tr) { tr.stop(); });
      overlay.remove();
      $("#kw-voice-record").focus();
      reportHeight();
    }
    cancel.addEventListener("click", close);
    navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }).then(function (s) {
      stream = s; go.focus();
    }, function () { close(); showError(t("voiceNoMic")); });

    go.addEventListener("click", function () {
      if (!stream) return;
      if (rec && rec.state === "recording") { rec.stop(); return; }
      var options = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus", "audio/webm"];
      var mime = "";
      for (var i = 0; i < options.length; i++) if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(options[i])) { mime = options[i]; break; }
      chunks = [];
      take = { source: "recorded", recordedStart: new Date().toISOString() };
      try { rec = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 32000 } : undefined); }
      catch (e) { rec = new MediaRecorder(stream); }
      rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
      rec.onstop = function () {
        if (timer) clearInterval(timer);
        take.recordedEnd = new Date().toISOString();
        take.durationMs = new Date(take.recordedEnd) - new Date(take.recordedStart);
        var type = ((rec && rec.mimeType) || mime || "audio/webm").split(";")[0];
        if (!/^audio\//.test(type)) type = "audio/webm";
        stream.getTracks().forEach(function (tr) { tr.stop(); });
        stream = null;
        overlay.remove();
        setVoice(new Blob(chunks, { type: type }), take);
      };
      var started = Date.now();
      rec.start(1000);
      overlay.classList.add("kw-rec-on");
      go.textContent = t("recStop");
      var tick = function () {
        var s = Math.floor((Date.now() - started) / 1000);
        timeEl.textContent = t("voiceListening") + " · " + Math.floor(Math.min(s, MAX_VOICE_SECONDS) / 60) + ":" +
          String(Math.min(s, MAX_VOICE_SECONDS) % 60).padStart(2, "0") + " / " + Math.floor(MAX_VOICE_SECONDS / 60) + ":" + String(MAX_VOICE_SECONDS % 60).padStart(2, "0");
        if (s >= MAX_VOICE_SECONDS && rec && rec.state === "recording") rec.stop();
      };
      tick();
      timer = setInterval(tick, 250);
    });
  }
  function setVoice(blob, info) {
    if (blob.size > MAX_VIDEO_BYTES) { showError(t("voiceBad")); return; }
    if (state.voice && state.voice.url) URL.revokeObjectURL(state.voice.url);
    info.blob = blob; info.mime = blob.type || "audio/webm"; info.size = blob.size; info.url = URL.createObjectURL(blob);
    state.voice = info;
    renderVoice();
  }
  function voiceFromFile(file) {
    clearError();
    if (!file) return;
    if (!/^audio\//.test(file.type || "")) { showError(t("voiceBad")); return; }
    var info = { source: "upload" };
    var probe = document.createElement("audio");
    probe.preload = "metadata";
    probe.onloadedmetadata = function () {
      if (isFinite(probe.duration)) info.durationMs = Math.round(probe.duration * 1000);
      URL.revokeObjectURL(probe.src);
      setVoice(file, info);
    };
    probe.onerror = function () { URL.revokeObjectURL(probe.src); showError(t("voiceBad")); };
    probe.src = URL.createObjectURL(file);
  }
  function renderVoice() {
    var box = $("#kw-voice-chosen"), v = state.voice;
    $("#kw-voice-buttons").hidden = !!v;
    box.hidden = !v;
    box.innerHTML = "";
    if (v) {
      var player = document.createElement("audio");
      player.src = v.url; player.controls = true; player.className = "kw-voice-preview";
      var label = document.createElement("p");
      label.className = "kw-hint";
      label.textContent = t("voiceReady") + (v.durationMs ? " · " + Math.round(v.durationMs / 1000) + " s" : "") + " · " + Math.max(1, Math.round(v.size / 1024)) + " KB";
      var again = document.createElement("button");
      again.type = "button"; again.className = "kw-btn"; again.innerHTML = "<span></span>";
      again.querySelector("span").textContent = v.source === "recorded" ? t("recAgain") : t("remove");
      again.addEventListener("click", function () {
        URL.revokeObjectURL(v.url);
        state.voice = null;
        renderVoice();
        if (v.source === "recorded") openVoiceRecorder();
      });
      box.appendChild(player); box.appendChild(label); box.appendChild(again);
    }
    reportHeight();
  }

  /** Upload the recordings one after the other: [{upload, rec, words: "video" | "voice"}]. */
  function uploadRecordings(queue) {
    var box = $("#kw-upload"), msg = $("#kw-upload-msg"), bar = $("#kw-upload-bar"), retry = $("#kw-upload-retry");
    var sent = [];
    function next() {
      var item = queue.shift();
      if (!item) {
        bar.hidden = true;
        msg.textContent = sent.map(function (w) { return t(w + "Sent"); }).join(" ");
        reportHeight();
        return;
      }
      box.hidden = false; retry.hidden = true; bar.hidden = false; bar.value = 0;
      msg.textContent = t(item.words + "Sending");
      reportHeight();
      var xhr = new XMLHttpRequest();
      xhr.open("PUT", new URL(item.upload.url, CFG.endpoint).href);
      xhr.setRequestHeader("Content-Type", item.rec.mime);
      xhr.setRequestHeader("X-Upload-Token", item.upload.token);
      xhr.upload.onprogress = function (e) { if (e.lengthComputable) bar.value = Math.round((e.loaded / e.total) * 100); };
      xhr.onload = function () {
        if (xhr.status >= 200 && xhr.status < 300) { sent.push(item.words); next(); return; }
        if (xhr.status === 404) { stop(item, false); return; } // link expired or already used: retrying won't help
        stop(item, true);
      };
      xhr.onerror = function () { stop(item, true); };
      xhr.send(item.rec.blob);
    }
    function stop(item, canRetry) {
      bar.hidden = true;
      msg.textContent = t(item.words + "Failed");
      retry.hidden = !canRetry;
      retry.onclick = function () { queue.unshift(item); next(); };
      reportHeight();
    }
    next();
  }

  /* ---------- link to the post or video (claims) ---------- */
  /** The pasted link as a full web address, or "" if it isn't one. Adds https:// to a bare address. */
  function cleanLink(raw) {
    var s = String(raw || "").trim();
    var found = s.match(/https?:\/\/\S+/i); // apps often paste "Look at this! https://…": keep the link
    if (found) s = found[0];
    if (!/^[a-z][a-z0-9+.-]*:/i.test(s)) s = "https://" + s;
    try {
      var u = new URL(s);
      if ((u.protocol !== "https:" && u.protocol !== "http:") || u.hostname.indexOf(".") < 1) return "";
      return u.href.slice(0, 500);
    } catch (e) {
      return "";
    }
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
      var v = state.video;
      if (v && sendsMetadata()) {
        p.video = { source: v.source, mime: v.mime, size: v.size, durationMs: v.durationMs, recordedStart: v.recordedStart,
          recordedEnd: v.recordedEnd, sentAt: new Date().toISOString(), location: v.location };
      }
    } else {
      p.channel = $("#kw-channel").value;
      var raw = $("#kw-link").value.trim();
      if (raw) p.link = cleanLink(raw) || false; // false: not a link, caught by validate()
    }
    var vn = state.voice;
    if (vn && sendsMetadata()) {
      p.voice = { source: vn.source, mime: vn.mime, size: vn.size, durationMs: vn.durationMs, recordedStart: vn.recordedStart,
        recordedEnd: vn.recordedEnd, sentAt: new Date().toISOString() };
    }
    return p;
  }
  function validate(p) {
    if (p.text.length < 10) return showError(t("errText"), $("#kw-text")), false;
    if (!p.county) return showError(t("errCounty"), $("#kw-county")), false;
    if (p.link === false) return showError(t("errLink"), $("#kw-link")), false;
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
      $("#kw-upload").hidden = true;
      var queue = [];
      if (res.video_upload && state.video) queue.push({ upload: res.video_upload, rec: state.video, words: "video" });
      if (res.voice_upload && state.voice) queue.push({ upload: res.voice_upload, rec: state.voice, words: "voice" });
      if (queue.length) uploadRecordings(queue);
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
    if (state.video && state.video.url) URL.revokeObjectURL(state.video.url);
    state.video = null; renderVideo(); $("#kw-upload").hidden = true;
    if (state.voice && state.voice.url) URL.revokeObjectURL(state.voice.url);
    state.voice = null; renderVoice();
    channelChosen = false; // a new report: let a pasted link pick the channel again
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
  // Pasting a link picks "Where did you see it?" for the reporter, unless they already chose.
  var channelChosen = false;
  $("#kw-channel").addEventListener("change", function () { channelChosen = true; });
  $("#kw-link").addEventListener("input", function () {
    var url = cleanLink(this.value);
    if (!url || channelChosen) return;
    var host = new URL(url).hostname.replace(/^(www|m|mobile|web|vm|vt)\./, "");
    var map = { "tiktok.com": "tiktok", "facebook.com": "facebook", "fb.watch": "facebook", "x.com": "x", "twitter.com": "x", "wa.me": "whatsapp", "chat.whatsapp.com": "whatsapp", "whatsapp.com": "whatsapp" };
    if (map[host]) $("#kw-channel").value = map[host];
  });
  $("#kw-voice-record").addEventListener("click", openVoiceRecorder);
  $("#kw-voice-file").addEventListener("change", function (e) { voiceFromFile(e.target.files[0]); e.target.value = ""; });
  $("#kw-record").addEventListener("click", openRecorder);
  $("#kw-video-camera").addEventListener("change", function (e) { videoFromFile(e.target.files[0], "camera_app"); e.target.value = ""; });
  $("#kw-video-file").addEventListener("change", function (e) { videoFromFile(e.target.files[0], "upload"); e.target.value = ""; });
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
