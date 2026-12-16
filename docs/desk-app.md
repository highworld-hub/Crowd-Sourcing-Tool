# Desk app (first version)

The desk app is the private website the Willow Health Media team uses to work on reports. It lives in [`desk-app/`](../desk-app/). It's plain HTML, CSS and JavaScript with no build step, and it talks only to the Kweli Afya API in [`backend/`](../backend/).

## What it does

| Screen | What you can do |
|---|---|
| **Sign in** | Enter your personal desk access code. You stay signed in until you close the browser tab. |
| **Dashboard** | Headline numbers, claim reports per day, active alerts, the county map, trending claims and verification progress. A topic filter narrows the claim figures. |
| **Alerts** | Possible outbreaks: incident reports of the same kind from one county within 72 hours, grouped automatically and rated low, medium or high. Record when the county health team was told, and close the alert when it's dealt with. The tab shows how many are active (red if any are high). |
| **Reports** | See new reports first. Filter by status, type, county or who they're assigned to, and search by reference, place or words in the report. The list refreshes every minute. |
| **One report** | Read the full report, see the photos, and spot pictures already sent with other reports. Show the reporter's contact details (logged), change the status, assign it, and add desk notes. |
| **Fact-checks** | The internal fact-check library. Start a fact-check from a claim report (or from scratch), link other reports of the same claim, write the verdict, headline, explanation and sources, and send it to an editor for approval. |
| **Story leads** | Internal briefs for the newsroom. Start one from an alert, a report or from scratch, tick the source material, fill the brief from the template and edit it, then copy it as plain text and mark it as sent. |
| **County map** | Kenya's 47 counties shaded by incident reports in the last 72 hours or claim reports in the last 30 days. Counties with an active alert are outlined (red high, amber medium, dashed blue low). Click a county to jump to its reports and alerts. |

Everything a desk user opens or changes is written to the audit log with their name: viewing a report, a photo or contact details, status changes, assignments and notes.

### Statuses

| Status | Meaning |
|---|---|
| New | Not looked at yet |
| Verifying | Someone is checking it |
| Confirmed | Checked and true. Pass incidents to the county health team. |
| Couldn't confirm | Checked, but no way to tell |
| False alarm | Checked and not true |
| Sent to fact-check | A claim that is being fact-checked (linked to a fact-check) |
| Rejected | Spam, abuse or not a health report |

## Outbreak alerts

Alerts are internal warnings for the desk. They are not published, and an alert is not proof of an outbreak: the reports in it still need checking.

**How reports are grouped.** When an incident report arrives, it joins its county's active alert of the same kind if that alert had a report in the last 72 hours. Otherwise, if another report of the same kind came from that county in the last 72 hours, the two start a new alert. A single report of unexplained deaths starts an alert on its own.

The kinds are: illness in people (including reports of deaths), animal illness, unsafe water or food, health service problems, and other events.

**Rating.** Reports marked *False alarm* or *Rejected* don't count.

| Rating | Rule |
|---|---|
| **High** | 4 or more reports, or 2 or more reports of deaths |
| **Medium** | 3 reports, 2 reports of sick animals, any report of deaths, or any report the desk confirmed |
| **Low** | 2 reports |

The rating updates by itself as reports arrive and as the desk changes their status. If email is set up (`KWELI_SMTP_*` and `KWELI_NOTIFY_EMAIL`), the desk gets an email when an alert starts or its rating goes up. The email has no contact details.

**What to do with an alert**
1. Open each report and check it: call the reporter, look at the photos. Mark each one *Confirmed* or *False alarm*.
2. Tell the county health team when it's warranted, usually the county disease surveillance coordinator. For high alerts, or any report of deaths, do this as soon as you've done a first check. Then use **Record that we told them** to note who you told, how and what they said.
3. If a report was grouped by mistake, **Remove** it. If one was missed, add it by reference.
4. **Close** the alert when it's dealt with, with the reason. Later reports from the county then start a new alert. A closed alert can be reopened.

Every step is in the alert's **History**. Only reports sent to the Kweli Afya API are grouped; reports that go to the Google Sheet are not.

## Fact-checks

Fact-checks are internal. They are not published; the newsroom uses approved ones as a source.

1. **Draft.** Anyone on the desk starts one, usually with **Start a fact-check from this report** on a claim report. The report is linked and its status becomes *Sent to fact-check*. Link more reports of the same claim to see how far it's spreading.
2. **Write it up.** Choose a verdict (False, Misleading, Missing context, True or Unproven), write an English headline and explanation, and add **at least one source**, preferably official (Ministry of Health, WHO, KEMRI, county health department). Kiswahili text is optional.
3. **Health expert (optional).** If you asked a doctor, nurse, pharmacist or other health expert, record their name, role and what they said. Recommended for high-harm claims, but not required.
4. **Send for approval.** A verdict, English headline, English explanation and a source are required.
5. **Editor approval.** One editor approves it or sends it back with a note.
   - The person who started a fact-check can't approve it.
   - Anyone can still edit it while it waits, so the editor always approves the final wording.
6. **Approved.** The fact-check is locked. Editors can add dated **corrections**, including a verdict change, so the newsroom can see what changed and when.

**Harm level** (low, medium, high) shows how urgently a claim needs a verdict. Vaccines, outbreaks and chronic disease start as high.

Each step is in the fact-check's **History**, taken from the audit log.

### Who is an editor

Editors are desk users listed in `KWELI_DESK_EDITORS` in `.env`, using the same names as in `KWELI_DESK_TOKENS`:

```
KWELI_DESK_EDITORS=["amina","james"]
```

Restart the API after changing it (`docker compose up -d api`). Have at least two editors, so each can approve the other's fact-checks.

## Dashboard

| Figure | What it counts |
|---|---|
| Active alerts | Alerts not yet closed, by rating |
| Claim reports, last 7 days | With the change against the 7 days before |
| Claims awaiting a verdict | Claim reports that are new, being checked or sent to fact-check, and not linked to an approved fact-check |
| Approved fact-checks | And how many are still in progress |
| Median days to a verdict | From the first report linked to a fact-check to its approval, across approved fact-checks |
| Story leads in draft | And how many were sent to the newsroom in the last 30 days |

Below them: claim reports per day for 30 days (hover a day for its count), the five most serious active alerts, the county map, **trending claims** (fact-checks with the most claim reports linked this week, against last week), and **verification progress** (claim reports by stage, verdicts of approved fact-checks, and where people saw the claims).

**Topic filter.** Claim reports get a topic only when they're linked to a fact-check, so with a topic chosen the claim figures count only linked reports. Alerts and the map aren't filtered. Link claim reports to fact-checks to keep these figures accurate.

## Story leads

A story lead is an internal brief for the Willow Health Media newsroom. Nothing is published from the desk; the newsroom does its own reporting and decides what to publish.

1. **Start** from an alert (**Start a story lead from this alert**), a report, or with **New story lead** on the Story leads page. Starting from an alert ticks its reports (not the false alarms). Starting from a report ticks it, and any approved fact-check linked to it.
2. **Tick the source material** with **Choose material**: incident reports from the last 7 days (from the lead's county, or all counties) and approved fact-checks.
3. **Fill from template** fills the empty boxes from the ticked material. It never overwrites what you wrote, and:
   - uses only structured facts (place, kind of event, numbers, desk status), never the report text, which can name people;
   - says how many reports are confirmed and marks the rest unverified;
   - doesn't name a disease, and notes that no diagnosis has been confirmed;
   - gives report references for follow-up, never contact details;
   - suggests standard public-health advice for the kind of event. Check it against current Ministry of Health guidance.
4. **Edit the brief:** verification status, county, topic, working headline, summary, what we know, what we don't know yet, follow-up with the reporter, possible angles, public-health advice, sources, and optionally a photo to flag from one of the ticked reports.
5. **Copy brief** saves your changes and puts the whole brief on the clipboard as plain text, for the newsroom's own tools. **Preview brief** shows it first. Each copy is logged.
6. **Mark as sent to newsroom** files it under *Sent to newsroom* and locks it. It needs a working headline and a summary. **Reopen to edit** makes it a draft again.

Before sending, check: unverified reports are marked unverified; no disease is named unless health authorities confirmed it; no reporter or patient can be identified; people to contact are named by role, not by name. For a flagged photo, check for faces, names and house numbers. The newsroom must get the sender's permission before using it.

**Draft with Claude** (when Claude is set up) is the alternative to the template. It reads the ticked reports, including their text and any Claude photo readings, and the approved fact-checks, then fills the empty boxes. It is told to use only that material, mark unverified reports, not name diseases or people, and name roles to contact. It can still make mistakes, so check every line. Contact details are never sent.

## Links to posts and videos (claims)

Claim reports have a box, **Link to the post or video**. Reporters tap *Share › Copy link* in TikTok, Facebook, YouTube, X, Instagram or WhatsApp and paste it. The form picks the link out of whatever the app pasted ("Watch this!! https://…"), and sets *Where did you see it?* from the link unless the reporter chose it themselves.

On the report page, **Where they saw it** shows the platform, the full link and **Open the post**. Open it from a work computer without signing in, commenting, reacting or downloading; if the post might be deleted, take a screenshot into the desk notes.

**Same post, several reports.** Links are compared in a standard form (tracking codes, `www.`/`m.` addresses and youtu.be short links removed), so reports of the same post are listed together: "2 other reports point to this post". Link them to the same fact-check. TikTok's `vm.tiktok.com` short links and the full address of the same video look different, so they aren't matched. The reports list shows "link to TikTok" and you can search by link.

The link is only stored and shown, never opened by the server. While the form sends to the Google Sheet, the link goes into the sheet's **Link** column (after the script update in [setup-google-sheet.md](setup-google-sheet.md)).

## Videos from the scene

Incident reports can include a short video, ideally **recorded inside the form** at the scene.

**For the reporter.** *Record a video* opens the phone's camera in the page. They film up to 30 seconds, watch it back, and send the report. The form keeps the file small (about 0.7 MB for 10 seconds). They can tick *Share my location while filming*. If the camera can't open in the page, the phone's camera app opens instead, and they can also *Choose a video* already on the phone. The report is saved first and the video uploads after it with a progress bar, so a weak connection can lose the video but never the report. *Try again* resends it.

**For the desk**, each video shows:

- **How it was made:** *Recorded in the form*, *Filmed with the phone's camera app*, or *Uploaded from the phone*.
- **Live:** for videos recorded in the form, how soon after filming it was sent (*Live* if within 15 minutes). This uses the phone's own clock for both times, so a wrong clock doesn't matter.
- **Where:** if the reporter shared their location, whether the phone was in the county they named. The exact point opens only with **Show exact location (logged)**.
- **The file's own data** (camera-app and uploaded videos): date, device, GPS, editing app, the same checks as photos.
- **Keyframes:** a frame every 3 seconds (up to 10). Each gets the photo checks: *seen before*, *Search the web*, *Read with Claude*. An old video reposted as new is usually caught here.
- **Play video (logged).** The video is converted to MP4 with all its hidden data removed; the original file is never kept.

If a video hasn't arrived, the card says so; if it couldn't be processed, it says why. Videos need the Kweli Afya API on your server: while the form sends to the Google Sheet, the video option is hidden.

**Embedding:** the WordPress embed (`embed.js`) lets the form use the camera, microphone and location; the browser still asks the reporter first.

## Photo metadata

Phones save hidden details in each photo: camera, date and time, GPS location, editing software, and sometimes Content Credentials (C2PA). The report form copies these details from the original photo, without the picture itself, and sends them with the shrunk photo. The server reads them with ExifTool and the C2PA library when the report arrives.

Under each photo the desk sees plain findings:

- **Location:** whether the GPS point is in the county the reporter named, in another county (and how far), near the border, or outside Kenya.
- **Date:** taken around the time of the report, or long before it (more than 7 days), or a date after the report (wrong camera clock).
- **Editing:** edited with an app like Photoshop, Snapseed or PicsArt; changed after it was taken; an editing history.
- **Content Credentials:** who signed them, what made the picture, and whether they say it was made or changed with generative AI. Only the metadata is received, so the credentials can't be matched to the exact image; treat them as what the file claims.
- **No camera data:** common for screenshots and photos sent through WhatsApp or social media. Not suspicious by itself; ask the reporter for the original.

**Show all metadata (logged)** opens everything the original held, including the exact GPS point with a map link. Each view is written to the audit log, like viewing contact details.

**How it's kept:** the findings (no coordinates) are stored with the photo. The full metadata, GPS included, is encrypted with the contact-details key. The photo the desk and newsroom see never carries metadata. Claude photo reading is given the findings, never the coordinates.

**What reporters are told:** while the form sends to the Google Sheet, it sends no metadata and keeps saying location data is removed. When it sends to the Kweli Afya API, the hint under the photo button says instead that where and when a photo was taken is kept privately to help check the report and never published (English and Kiswahili; have a native speaker check the Kiswahili). Mention this in the privacy notice and the ODPC registration.

**Limits:** JPEG and PNG photos only. Many phones remove location when sharing a photo, and WhatsApp removes all metadata, so expect most photos to have little or none.

## Reverse image search

**Search the web for this photo** (under each report photo) asks Google Cloud Vision where else the picture appears online. It shows:

- pages using the **same picture**, listed first, and pages using **part of it**
- a label: *Already online*, *Similar online* or *Not found online*
- Google's guess at what the picture shows. This is a guess about the picture, not a diagnosis.

Google doesn't give dates. Open the pages and check when they were published: if the picture was online before the report, it is probably recycled from another time or place. *Not found online* doesn't prove a photo is new, because pictures shared only on WhatsApp can't be searched.

Results are saved with the photo, so each photo is only searched (and paid for) once; **Search again** runs a fresh search. Each search is logged. Only the cleaned photo is sent to Google: no metadata, report text or contact details.

**Turning it on:** in Google Cloud, create a project, turn on the **Cloud Vision API** and billing, and create an **API key restricted to the Cloud Vision API**. Put it in `.env` as `KWELI_GOOGLE_VISION_API_KEY=...` and restart the API (`docker compose up -d api`). Set a budget alert in Google Cloud Billing. Google gives a free monthly allowance and then charges per search; check the current Cloud Vision pricing. Without a key, the button doesn't appear.

## AI-generated image check

**Check for AI** (under each photo and video keyframe) sends the picture to Hive's detector and shows:

- how likely it is to be AI-generated, worded as *Very likely*, *Possibly*, *Unclear* or *Likely not*
- which generator it looks most like (for example Midjourney or DALL·E), when Hive is at least 30% sure
- a deepfake score for faces

It is **one signal, not proof**. Detectors make mistakes both ways, especially on pictures sent through WhatsApp or screenshotted. Weigh it with the metadata, reverse image search and Claude's reading. Results are saved, so each picture is checked (and paid for) once; **Check again** runs a fresh check. Each check is logged. Only the cleaned picture is sent: no metadata, report text or contact details.

**Turning it on:** create a Hive account at thehive.ai, create a project with **AI-generated image and video detection**, copy its **API key** into `.env` as `KWELI_HIVE_API_KEY=...`, and restart the API. Ask Hive about NGO or newsroom pricing.

## Voice notes and transcripts

Any report (incident or claim) can include a **voice note** of up to 60 seconds, for people who would rather speak than type. *Record a voice note* uses the phone's microphone inside the form (about 4 KB a second); *Choose a recording* takes an existing audio file. Like videos, it uploads after the report is saved, and only when the form sends to the Kweli Afya API.

**What is said** in every voice note and video is written down automatically on our own server (faster-whisper, an open Whisper model): nothing is sent elsewhere. The desk sees the transcript, its language, and the timings, and can search reports by what was said. Claude story-lead drafts use it too.

The transcript follows the language the reporter chose for the form (English or Kiswahili), unless the recording is clearly in the other one. In testing, the automatic language guess on its own sometimes mistook Kiswahili for another language entirely. Kiswahili is less accurate than English: names, places and some words come out misspelt. **Listen before quoting a transcript.**

**Settings:** `KWELI_TRANSCRIPTION=off` switches it off. `KWELI_WHISPER_MODEL=small` (default) works on an ordinary server; `medium` is noticeably better for Kiswahili but needs about 3 GB of memory and is slower. The model is downloaded once, on first use (small: about 470 MB), into the `models` volume.

## Claude photo reading

On a report with photos, **Read with Claude** asks Claude (Opus 5.5) to describe the photo for the desk:

- what it shows, and whether it fits the report (fits, unclear, doesn't fit), with the reason
- any readable text, copied exactly
- clues to time and place
- signs the photo is old, reused or edited
- anything that could identify someone (faces, names, house numbers, number plates), so it can be blurred or cropped
- checks to do next

The reading is a suggestion, not a verdict. It's saved with the photo, so it's only paid for once; **Read again** asks for a fresh one. Each reading is logged.

**What goes to Anthropic:** the photo (already stripped of location and camera data) and the report's text, county, place, kind and numbers. Reporters' contact details are never sent. Mention this in the privacy notice before going public.

**Turning it on:** create an API key at console.anthropic.com (Settings, API keys), put it in `.env` as `KWELI_ANTHROPIC_API_KEY=...`, and restart the API (`docker compose up -d api`). Without a key, the buttons don't appear. Each reading or draft is billed to that Anthropic account; set a monthly spend limit in the Console. If Claude declines a request, it's retried automatically on another model; if that also fails, the desk sees a plain message and checks the photo by hand.

## Run it on your PC

You need Docker Desktop running. From the project folder in the VS Code terminal:

1. Start everything (database, API and desk app):
   ```powershell
   docker compose up -d
   ```
2. Make yourself a desk access code (use your own name, letters and underscores only):
   ```powershell
   docker compose exec api python -m app.tokens new yourname
   ```
   It prints the code once and a line starting with `yourname:`. Keep the code private.
3. Open `.env` and add that `yourname:…` line to `KWELI_DESK_TOKENS`, in quotes. Separate several people with commas:
   ```
   KWELI_DESK_TOKENS=["yourname:9f2c…","amina:41ab…"]
   ```
4. Restart the API so it reads the new list:
   ```powershell
   docker compose up -d api
   ```
5. Open **http://localhost:8080** and sign in with your code.

Changes to files in `desk-app/` show up when you reload the page.

## Settings

[`desk-app/config.js`](../desk-app/config.js):

| Setting | Meaning |
|---|---|
| `apiBase` | Address of the Kweli Afya API. `http://localhost:8000` on your PC, your API address on the server. |
| `pageSize` | Reports per page in the inbox |
| `refreshSeconds` | How often the inbox checks for new reports |

The API only accepts requests from addresses listed in `KWELI_ALLOWED_ORIGINS`, so the desk app's address must be in that list (`http://localhost:8080` on your PC).

## Security notes for this version

- **Sign in with Microsoft** is the main way in: Willow Health Media work accounts, with two-factor sign-in enforced by Microsoft, and only work emails on `KWELI_DESK_MEMBERS`. Setup: [sign-in.md](sign-in.md).
- To remove someone's access, take their email off `KWELI_DESK_MEMBERS` and restart the API; they're locked out at once.
- **Access codes are temporary.** Keep them only while testing Microsoft sign-in, then set `KWELI_ACCESS_CODES_ENABLED=false`.
- The sign-in is kept in the browser tab's session storage and is cleared when the tab closes; it also ends after 12 hours or on **Sign out**. Use the desk only on work devices, and sign out on shared computers.
- Contact details are shown only when someone clicks **Show contact details**, and that click is logged.

## Next versions

- Deploying the desk app to the server alongside the API
