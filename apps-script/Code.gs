/**
 * Kweli Afya intake: saves reports from the embedded form to a Google Sheet,
 * and photos to a private Google Drive folder.
 *
 * Setup: see docs/setup-google-sheet.md. In short:
 *   1. Create a Google Sheet, open Extensions > Apps Script, paste this file
 *      and appsscript.json.
 *   2. Run setup() once and allow access.
 *   3. Deploy > New deployment > Web app (Execute as: Me, Who has access: Anyone).
 *   4. Put the /exec URL in report-form/config.js.
 *
 * Optional Script Properties (Project Settings > Script properties):
 *   NOTIFY_EMAIL   comma-separated addresses told about each new incident report
 *   PHOTO_FOLDER_ID  set automatically by setup()
 *
 * Nothing in a report is ever executed or treated as a formula.
 */

var SHEET_NAME = "Reports";
var HEADERS = [
  "Received (EAT)", "Reference", "Type", "Language", "County", "Place", "Category",
  "Started", "Affected", "Channel", "Report text", "Photos", "Contact",
  "Status", "Assigned to", "Desk notes", "Embedded on", "Link"
];
var LIMITS = { text: 4000, place: 200, contact: 120, photos: 3, photoBytes: 4 * 1024 * 1024, perMinute: 60 };

var COUNTIES = ["Baringo","Bomet","Bungoma","Busia","Elgeyo-Marakwet","Embu","Garissa","Homa Bay","Isiolo","Kajiado","Kakamega","Kericho","Kiambu","Kilifi","Kirinyaga","Kisii","Kisumu","Kitui","Kwale","Laikipia","Lamu","Machakos","Makueni","Mandera","Marsabit","Meru","Migori","Mombasa","Murang'a","Nairobi","Nakuru","Nandi","Narok","Nyamira","Nyandarua","Nyeri","Samburu","Siaya","Taita-Taveta","Tana River","Tharaka-Nithi","Trans Nzoia","Turkana","Uasin Gishu","Vihiga","Wajir","West Pokot"];
var CATEGORIES = { illness: "Illness cluster", water: "Unsafe water or food", deaths: "Unexplained deaths", animals: "Sick or dying animals", facility: "Health facility problem", other: "Other" };
var STARTED = { today: "Today", days: "Last few days", week: "Over a week ago" };
var CHANNELS = { whatsapp: "WhatsApp", facebook: "Facebook", tiktok: "TikTok", x: "X (Twitter)", radio: "Radio or TV", community: "Community", other: "Other" };

/** Run once from the editor: creates the sheet headers and the private photo folder. */
function setup() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sheet = ss.getSheetByName(SHEET_NAME) || ss.insertSheet(SHEET_NAME);
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(HEADERS);
    sheet.setFrozenRows(1);
    sheet.getRange(1, 1, 1, HEADERS.length).setFontWeight("bold").setBackground("#144373").setFontColor("#ffffff");
    sheet.setColumnWidth(11, 420);
    var status = SpreadsheetApp.newDataValidation().requireValueInList(["New", "Verifying", "Confirmed", "Not confirmed", "False alarm", "Sent to review", "Rejected"], true).build();
    sheet.getRange(2, 14, sheet.getMaxRows() - 1, 1).setDataValidation(status);
  }
  var props = PropertiesService.getScriptProperties();
  if (!props.getProperty("PHOTO_FOLDER_ID")) {
    var folder = DriveApp.createFolder("Kweli Afya report photos (private)");
    props.setProperty("PHOTO_FOLDER_ID", folder.getId());
  }
  Logger.log("Setup complete. Photo folder: " + props.getProperty("PHOTO_FOLDER_ID"));
}

/** Health check: open the /exec URL in a browser to confirm the deployment works. */
function doGet() {
  return json_({ ok: true, service: "kweli-afya-intake" });
}

function doPost(e) {
  try {
    if (!e || !e.postData || !e.postData.contents) return json_({ ok: false, error: "empty" });
    if (e.postData.contents.length > 20 * 1024 * 1024) return json_({ ok: false, error: "too_large" });

    var body = JSON.parse(e.postData.contents);
    var type = body.type === "claim" ? "claim" : "incident";
    var ref = makeRef_(type);

    // Spam traps: a filled hidden field or a form sent in under 3 seconds gets a normal-looking
    // answer, but nothing is saved.
    var meta = body.meta || {};
    if (meta.hp || (typeof meta.elapsedMs === "number" && meta.elapsedMs < 3000)) return json_({ ok: true, ref: ref });
    if (!underRateLimit_()) return json_({ ok: false, error: "busy" });

    var r = validate_(body, type);
    if (!r.ok) return json_({ ok: false, error: r.error });

    var photoLinks = savePhotos_(body.photos, ref);

    var row = [
      new Date(),
      ref,
      type === "incident" ? "Incident" : "Claim",
      body.lang === "sw" ? "Kiswahili" : "English",
      r.county,
      r.place,
      type === "incident" ? (CATEGORIES[body.category] || "Other") : "",
      type === "incident" ? (STARTED[body.started] || "") : "",
      type === "incident" && r.affected ? r.affected : "",
      type === "claim" ? (CHANNELS[body.channel] || "Other") : "",
      r.text,
      photoLinks.join("\n"),
      r.contact,
      "New",
      "",
      "",
      clean_(String(meta.embeddedOn || ""), 120),
      type === "claim" ? cleanLink_(body.link) : ""
    ].map(safeCell_);

    var lock = LockService.getScriptLock();
    lock.waitLock(20000);
    try {
      var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(SHEET_NAME);
      if (!sheet) throw new Error("Run setup() first: sheet '" + SHEET_NAME + "' is missing.");
      // Sheets made before the Link column existed get its header added once, at the end.
      if (sheet.getRange(1, HEADERS.length).getValue() === "") {
        sheet.getRange(1, HEADERS.length).setValue(HEADERS[HEADERS.length - 1])
          .setFontWeight("bold").setBackground("#144373").setFontColor("#ffffff");
      }
      sheet.appendRow(row);
    } finally {
      lock.releaseLock();
    }

    if (type === "incident") notify_(ref, r, body, photoLinks.length);
    return json_({ ok: true, ref: ref });
  } catch (err) {
    console.error(err && err.stack ? err.stack : err);
    return json_({ ok: false, error: "server" });
  }
}

/* ---------- helpers ---------- */

function validate_(b, type) {
  var text = clean_(b.text, LIMITS.text);
  if (text.length < 10) return { ok: false, error: "text" };
  if (b.consent !== true) return { ok: false, error: "consent" };
  if (COUNTIES.indexOf(b.county) === -1) return { ok: false, error: "county" };
  var affected = parseInt(b.affected, 10);
  return {
    ok: true,
    text: text,
    county: b.county,
    place: type === "incident" ? clean_(b.place, LIMITS.place) : "",
    contact: clean_(b.contact, LIMITS.contact),
    affected: isFinite(affected) && affected > 0 ? Math.min(affected, 1000000) : null
  };
}

function savePhotos_(photos, ref) {
  if (!photos || !photos.length) return [];
  var folderId = PropertiesService.getScriptProperties().getProperty("PHOTO_FOLDER_ID");
  if (!folderId) throw new Error("Run setup() first: no photo folder.");
  var folder = DriveApp.getFolderById(folderId);
  var links = [];
  photos.slice(0, LIMITS.photos).forEach(function (p, i) {
    if (!p || typeof p.data !== "string") return;
    var bytes = Utilities.base64Decode(p.data);
    if (bytes.length > LIMITS.photoBytes) return;
    // Accept JPEG only (the form re-encodes every photo to JPEG). Check the file's magic bytes.
    if (!(bytes[0] === -1 && bytes[1] === -40)) return;
    var file = folder.createFile(Utilities.newBlob(bytes, "image/jpeg", ref + "-" + (i + 1) + ".jpg"));
    var taken = p.takenAt ? clean_(String(p.takenAt), 40) : "";
    file.setDescription("Report " + ref + (taken ? " · file date " + taken : ""));
    links.push(file.getUrl());
  });
  return links;
}

function notify_(ref, r, body, photoCount) {
  var to = PropertiesService.getScriptProperties().getProperty("NOTIFY_EMAIL");
  if (!to) return;
  try {
    // Contact details are left out of the email on purpose.
    MailApp.sendEmail({
      to: to,
      subject: "Kweli Afya: new incident report " + ref + " (" + r.county + ")",
      body: [
        "Reference: " + ref,
        "County: " + r.county + (r.place ? " · " + r.place : ""),
        "Category: " + (CATEGORIES[body.category] || "Other"),
        "Started: " + (STARTED[body.started] || "not given"),
        "Affected: " + (r.affected || "not given"),
        "Photos: " + photoCount,
        "",
        r.text,
        "",
        "Open the Reports sheet to follow up. This report is unverified."
      ].join("\n")
    });
  } catch (err) {
    console.error("notify failed: " + err);
  }
}

function underRateLimit_() {
  var cache = CacheService.getScriptCache();
  var key = "rate_" + Math.floor(Date.now() / 60000);
  var n = parseInt(cache.get(key) || "0", 10) + 1;
  cache.put(key, String(n), 120);
  return n <= LIMITS.perMinute;
}

function makeRef_(type) {
  var ymd = Utilities.formatDate(new Date(), "Africa/Nairobi", "yyMMdd");
  var chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789", s = "";
  for (var i = 0; i < 4; i++) s += chars.charAt(Math.floor(Math.random() * chars.length));
  return (type === "incident" ? "IN-" : "KA-") + ymd + "-" + s;
}

/** Trim, drop control characters and cap the length. */
function clean_(v, max) {
  return String(v == null ? "" : v).replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "").trim().slice(0, max);
}

/** A claim's link to the post or video: only plain web addresses are kept, never anything else. */
function cleanLink_(v) {
  var s = clean_(v, 500);
  var m = s.match(/^https?:\/\/[^\s"'<>]+$/i);
  return m ? m[0] : "";
}

/** Stop text such as "=IMPORTXML(...)" from being treated as a spreadsheet formula. */
function safeCell_(v) {
  if (typeof v === "string" && /^[=+\-@\t\r]/.test(v)) return "'" + v;
  return v;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
