# Kweli Afya API (backend)

FastAPI, PostgreSQL with PostGIS, and Redis. It receives reports from the public form and serves them to the verification desk. Code is in [`backend/`](../backend/).

## Run it on your computer

You need **Docker Desktop**. On Windows it also needs WSL, and the installer sets that up.

```bash
cp .env.example .env
# put a key in KWELI_CONTACT_KEY (the command is in the file)
docker compose up
```

- API documentation: http://localhost:8000/docs
- Health check: http://localhost:8000/health

To try it with the form, set `endpoint: "http://localhost:8000/v1/reports"` in `report-form/config.js` and open the form with VS Code's Live Server.

## Run the tests

They run automatically on GitHub for every push that changes `backend/`: see the **Backend tests** workflow under the repository's **Actions** tab. To run them locally:

```bash
docker compose up -d db
docker compose run --rm api sh -c "pip install -e '.[dev]' && ruff check . && pytest"
```

## The API

### Public

| Method | Path | What it does |
|---|---|---|
| `POST` | `/v1/reports` | Receives a report from the form. It accepts JSON sent as `text/plain`, so browsers send it without an extra CORS check. It returns `{"ok": true, "ref": "IN-261214-7KQ4"}`. |
| `GET` | `/health` | Returns `{"ok": true, "db": true}` when the API can reach the database |

**Protections on `POST /v1/reports`:**
- **Field checks:** the 47 counties, the known categories and channels, the consent box, and text length limits.
- **Rate limits:** per sender and in total.
- **Bot traps:** a hidden field and a minimum fill time. Bots get a normal-looking answer, but nothing is saved.
- **Photos:** at most 3 and 4 MB each. Each is decoded, re-encoded as JPEG with all metadata removed, and fingerprinted (SHA-256 and a 64-bit dHash).
- **Contact details** are encrypted before they're stored.
- **Sender addresses** are stored only as salted hashes.

### Desk (needs `Authorization: Bearer <token>`)

| Method | Path | What it does |
|---|---|---|
| `GET` | `/v1/desk/me` | Who is signed in, and the list of desk users (for assigning reports) |
| `GET` | `/v1/desk/reports?kind=&status=&county=&assigned=&q=&since=&limit=&offset=` | List reports, newest first. `assigned` is a desk user or `none`; `q` searches the reference, place and text. The `X-Total-Count` header gives the number of matches. Contact details are never included. |
| `GET` | `/v1/desk/reports/{ref}` | One report with its photos and notes. Each photo lists other reports where the same picture was sent (`seen_before`). |
| `GET` | `/v1/desk/reports/{ref}?include_contact=true` | Also decrypts the contact details. Logged. |
| `PATCH` | `/v1/desk/reports/{ref}` | Change `status`, `assigned_to` (a desk user, or `""` to unassign) and/or add a `note`, for example `{"status": "verifying", "assigned_to": "amina", "note": "Called the county team"}`. Each change is logged. |
| `GET` | `/v1/desk/attachments/{id}` | Download a photo. Logged. |
| `GET` | `/v1/desk/counties/summary` | Incident reports (72 hours) and claim reports (30 days) per county, for the map |

### Fact-checks (needs `Authorization: Bearer <token>`)

| Method | Path | What it does |
|---|---|---|
| `GET` | `/v1/desk/factchecks?status=&topic=&verdict=&q=&limit=&offset=` | List fact-checks, most recently changed first. `X-Total-Count` gives the number of matches. |
| `POST` | `/v1/desk/factchecks` | Start one: `{"claim": "...", "topic": "vaccines", "report_refs": ["KA-..."]}`. Harm defaults by topic. |
| `GET` | `/v1/desk/factchecks/{ref}` | One fact-check with linked reports, approvals, corrections and history |
| `PATCH` | `/v1/desk/factchecks/{ref}` | Edit claim, topic, harm, verdict, headlines, explanations, sources. Not allowed once approved. Allowed while waiting for approval. |
| `POST` | `/v1/desk/factchecks/{ref}/links` | Link a report: `{"report_ref": "KA-..."}`. Moves a new report to *Sent to fact-check*. |
| `DELETE` | `/v1/desk/factchecks/{ref}/links/{report_ref}` | Unlink a report |
| `POST` | `/v1/desk/factchecks/{ref}/submit` | Send for editor approval (needs verdict, English headline, English explanation and a source) |
| `POST` | `/v1/desk/factchecks/{ref}/approve` | Editors only, and not the person who started it. One approval locks it. |
| `POST` | `/v1/desk/factchecks/{ref}/send-back` | Editors only: `{"note": "What needs to change"}` |
| `POST` | `/v1/desk/factchecks/{ref}/corrections` | Editors only, approved fact-checks: `{"note": "...", "verdict": "context"}` |

Editors are the desk users listed in `KWELI_DESK_EDITORS`. `PATCH` also takes optional `expert_name` and `expert_note` for a health expert the desk consulted.

### Outbreak alerts

Incident reports are grouped into alerts automatically as they arrive (rules in [`backend/app/alerts.py`](../backend/app/alerts.py) and [desk-app.md](desk-app.md#outbreak-alerts)). Changing a report's status re-rates its alert. An email goes to `KWELI_NOTIFY_EMAIL` when an alert starts or its rating goes up.

| Method | Path | What it does |
|---|---|---|
| `GET` | `/v1/desk/alerts?status=active&county=&severity=&group=&limit=&offset=` | List alerts, most serious first. `status` is `active` (default), `closed` or `all`. `X-Total-Count` gives the number of matches. |
| `GET` | `/v1/desk/alerts/{ref}` | One alert with its reports and history |
| `POST` | `/v1/desk/alerts/{ref}/informed` | Record that the county health team was told: `{"note": "Who, how, what they said"}` |
| `POST` | `/v1/desk/alerts/{ref}/close` | Close it: `{"note": "Why"}` |
| `POST` | `/v1/desk/alerts/{ref}/reopen` | Reopen a closed alert |
| `POST` | `/v1/desk/alerts/{ref}/reports` | Add an incident report from the same county: `{"report_ref": "IN-..."}` |
| `DELETE` | `/v1/desk/alerts/{ref}/reports/{report_ref}` | Remove a wrongly grouped report |

Report details include `alert` (the alert the report is in, if any), and `/v1/desk/counties/summary` includes `active_alerts` and `alert_severity` per county.

### Story leads

Internal briefs for the newsroom (rules in [`backend/app/leads.py`](../backend/app/leads.py) and [desk-app.md](desk-app.md#story-leads)).

| Method | Path | What it does |
|---|---|---|
| `GET` | `/v1/desk/leads?status=&county=&q=&limit=&offset=` | List leads, most recently changed first. `status` is `draft` or `sent`. `X-Total-Count` gives the number of matches. |
| `POST` | `/v1/desk/leads` | Start one: `{"alert_ref": "AL-..."}`, `{"report_ref": "IN-..."}`, `{"fact_check_ref": "FC-..."}` or `{}` |
| `GET` | `/v1/desk/leads/{ref}` | One lead with its material, photos to choose from and history |
| `GET` | `/v1/desk/leads/{ref}/options?all_counties=` | Material that can be ticked: incident reports from the last 7 days and approved fact-checks |
| `PUT` | `/v1/desk/leads/{ref}/material` | Set the ticked material: `{"report_refs": [...], "fact_check_refs": [...]}` |
| `PATCH` | `/v1/desk/leads/{ref}` | Edit the brief: `verification`, `county`, `topic`, `title`, `summary`, `known`, `unknown`, `reporter_followup`, `angles`, `advice`, `sources`, `photo_id`, `photo_note` |
| `POST` | `/v1/desk/leads/{ref}/template` | Fill empty parts from the ticked material |
| `POST` | `/v1/desk/leads/{ref}/brief` | The brief as plain text (logged): `{"text": "..."}` |
| `POST` | `/v1/desk/leads/{ref}/sent` | Mark as sent to the newsroom (needs a headline and summary) |
| `POST` | `/v1/desk/leads/{ref}/reopen` | Make a sent lead a draft again |

Report and alert details include `story_leads`.

### Links (claims)

Claim reports may include `link`: the post or video the reporter saw. It must be an `http(s)` web address (422 with `fields: ["link"]` otherwise); a bare address gets `https://`, and any user name or password in it is dropped. [`backend/app/links.py`](../backend/app/links.py) stores the link, a standard form for matching (`link_canonical`: tracking codes, `www.`/`m.` and youtu.be short links removed) and the platform (`link_platform`). Report summaries include `link_platform`; details include `link` and `same_link` (other reports with the same post). The reports search also matches links. Links are never fetched by the server. Incident reports don't keep links.

### Videos

An incident report may announce a video in `POST /v1/reports` (`video`: `source` of `recorded`, `camera_app` or `upload`, plus `mime`, `size`, `durationMs`, `recordedStart`, `recordedEnd`, `sentAt` on the phone's clock, and an optional `location` the reporter chose to share). The answer then includes `video_upload: {url, token}`. Code: [`backend/app/video.py`](../backend/app/video.py).

| Method | Path | What it does |
|---|---|---|
| `PUT` | `/v1/reports/{ref}/video` | The video file as the body, `Content-Type: video/...`, `X-Upload-Token: <token>`. One upload per token, valid for `KWELI_VIDEO_UPLOAD_HOURS` (2), up to `KWELI_MAX_VIDEO_BYTES` (60 MB). Answers 202; processing runs after. |
| `GET` | `/v1/desk/videos/{id}` | The converted MP4 (logged as `video.viewed`) |
| `GET` | `/v1/desk/videos/{id}/details` | The location while filming and the file's full metadata (logged) |

Processing (FFmpeg and ExifTool, in the API image): read the original's metadata, convert to MP4 (H.264/AAC, at most 1280 px, no metadata, cut at `KWELI_MAX_VIDEO_SECONDS`), take a keyframe every `KWELI_KEYFRAME_EVERY_SECONDS` (3) up to `KWELI_MAX_KEYFRAMES` (10), then delete the original. Keyframes are `attachments` with `video_id` and `frame_ms`, so the photo checks work on them. Report details include `videos` (with `keyframes`); `photos` and `video_count` count them separately. Processing runs in the web process for now; move it to a job queue when volumes grow.

### Photo metadata

Each photo in `POST /v1/reports` may carry `meta`: the original file's metadata sections (JPEG APP segments or PNG text, EXIF and C2PA chunks), base64, without the picture. Without it, the upload itself is read. On arrival [`backend/app/photometa.py`](../backend/app/photometa.py) runs ExifTool and c2pa-python on it and stores:

- `attachments.meta_summary`: findings for the desk (camera, dates, software, GPS county check, Content Credentials, plain-English findings). No coordinates.
- `attachments.meta_encrypted`: everything ExifTool and C2PA found, GPS included, encrypted with `KWELI_CONTACT_KEY`.

The county check uses the county boundaries in `backend/app/data/county_shapes.json` (geoBoundaries, about 200 m precision). Report details include `metadata` and `has_full_metadata` per photo.

| Method | Path | What it does |
|---|---|---|
| `GET` | `/v1/desk/attachments/{id}/metadata` | Everything in the original's metadata, GPS included. Logged as `attachment.metadata_viewed`. |

The API image installs ExifTool (`libimage-exiftool-perl`); so does the GitHub test workflow.

### Sign-in

Desk requests carry `Authorization: Bearer <token>`: a desk session from Sign in with Microsoft (starts with `kws_`), or, while `KWELI_ACCESS_CODES_ENABLED` is on, a personal access code. Setup and settings: [sign-in.md](sign-in.md). Code: [`backend/app/microsoft.py`](../backend/app/microsoft.py), [`backend/app/routers/auth.py`](../backend/app/routers/auth.py).

| Method | Path | What it does |
|---|---|---|
| `GET` | `/v1/auth/config` | Which sign-in methods to offer: `{"microsoft": true, "access_codes": false}` |
| `GET` | `/v1/auth/microsoft/start?return_to=` | Browser visit: begins Sign in with Microsoft (state, nonce, PKCE). `return_to` must be an allowed origin. |
| `GET` | `/v1/auth/microsoft/callback` | Microsoft returns here. Checks the ID token (signature, tenant, audience, nonce) and `KWELI_DESK_MEMBERS`, then sends the browser back to the desk with a one-time code. |
| `POST` | `/v1/auth/exchange` | `{"code": "..."}` → `{"token", "email", "name", "expires_at"}`. Codes work once, for 90 seconds. |
| `POST` | `/v1/auth/logout` | Ends the current session. |

Sessions are stored hashed in `desk_sessions` and stop working when they expire (`KWELI_SESSION_HOURS`, default 12), on sign-out, or when the email leaves `KWELI_DESK_MEMBERS`. Sign-ins, sign-outs and refusals are audited.

### Reverse image search

Set `KWELI_GOOGLE_VISION_API_KEY` (an API key restricted to the Cloud Vision API) to turn it on; `/v1/desk/me` then returns `"web_search": true`. Without it the endpoint returns 503 with a plain message. Code: [`backend/app/websearch.py`](../backend/app/websearch.py). The key is sent in a header, never in the address. Only the cleaned photo is sent.

| Method | Path | What it does |
|---|---|---|
| `POST` | `/v1/desk/attachments/{id}/web-search?again=` | Google Cloud Vision Web Detection: pages with the same or part of the picture, similar images, best guess and web entities. Saved in `web_searches` and reused unless `again=true`. Logged as `attachment.web_searched`. Report details include the latest search per photo. |

### AI-generated image check

Set `KWELI_HIVE_API_KEY` to turn it on (`/v1/desk/me` returns `"ai_check": true`). Code: [`backend/app/aicheck.py`](../backend/app/aicheck.py): POST `https://api.thehive.ai/api/v2/task/sync`, header `authorization: token <key>`, multipart field `media`; scores read from `status[0].response.output[0].classes`.

| Method | Path | What it does |
|---|---|---|
| `POST` | `/v1/desk/attachments/{id}/ai-check?again=` | `ai_generated` (0 to 1), `likely_source`, `deepfake`, `inconclusive`. Saved in `ai_checks`, reused unless `again=true`, logged as `attachment.ai_checked`. Report details include the latest check per photo and keyframe. |

### Transcripts and voice notes

Reports may include `voice` (same shape as `video`, with an `audio/...` type) for incidents and claims; the answer then includes `voice_upload`, uploaded like videos. Recordings have `kind` `video` or `audio`. After processing, anything with sound is transcribed on the server ([`backend/app/transcribe.py`](../backend/app/transcribe.py), faster-whisper; FFmpeg decodes the sound): `transcript_status` is `pending`, `done` or `failed`, and `transcript` has `text`, `language` (`en`/`sw`), `segments` and `model`. Settings: `KWELI_TRANSCRIPTION` (`local`/`off`), `KWELI_WHISPER_MODEL`, `KWELI_WHISPER_MODELS_DIR`. The reports search matches transcripts. Tests run with transcription off and a fake model; `RUN_WHISPER=1 pytest` runs the real model once.

### Claude

Set `KWELI_ANTHROPIC_API_KEY` to turn these on (`/v1/desk/me` returns `"claude": true`). Without it they return 503 with a plain message. Code: [`backend/app/claude.py`](../backend/app/claude.py). Requests use Claude Opus 5.5 (`KWELI_CLAUDE_MODEL`), structured outputs and server-side fallbacks. Contact details are never sent.

| Method | Path | What it does |
|---|---|---|
| `POST` | `/v1/desk/attachments/{id}/read?again=` | Claude's reading of a photo: description, text in the photo, fit with the report, time and place clues, signs of reuse, identifying details, checks to do. Saved in `photo_readings` and reused unless `again=true`. Logged. Report details include the latest reading per photo. |
| `POST` | `/v1/desk/leads/{ref}/draft` | Fill a story lead's empty parts with a Claude draft from its ticked material |

### Dashboard

| Method | Path | What it does |
|---|---|---|
| `GET` | `/v1/desk/dashboard?topic=` | Headline numbers, claim reports per day (30 days, Nairobi dates), trending fact-checks, claim stages, verdicts and channels. `topic` narrows claim figures to reports linked to a fact-check of that topic. |

**Statuses:** `new`, `verifying`, `confirmed`, `not_confirmed`, `false_alarm`, `sent_to_review`, `rejected`.

## Data

| Table | Holds |
|---|---|
| `counties` | The 47 counties with their official codes. There's space for boundary shapes (PostGIS), which will be loaded later. |
| `reports` | One row per report. `contact_encrypted` is unreadable without `KWELI_CONTACT_KEY`. |
| `attachments` | Photo details and fingerprints. The files themselves are in private storage. |
| `desk_notes` | Notes the desk adds to a report |
| `alerts`, `alert_reports` | Outbreak alerts and the reports in them. A report is in at most one alert. |
| `story_leads`, `story_lead_reports`, `story_lead_fact_checks` | Story leads and their ticked material |
| `photo_readings` | Claude's readings of report photos |
| `web_searches` | Reverse image search results for report photos |
| `desk_sessions`, `login_handoffs`, `auth_requests` | Desk sign-in sessions (hashed), one-time sign-in codes, and sign-ins in progress |
| `videos` | Recordings: videos from the scene and voice notes (`kind`); status, how live, location check (coordinates encrypted), metadata, transcript, the converted file |
| `ai_checks` | AI-generated image checks on photos and keyframes |
| `attachments.meta_summary`, `attachments.meta_encrypted` | Photo metadata findings, and the full metadata with GPS, encrypted |
| `audit_events` | Who did what and when. The database refuses changes and deletions. |

Database changes go in `backend/alembic/versions/` as numbered migrations. They run automatically when the API starts.

## Settings

All settings are environment variables starting with `KWELI_`. See [`backend/app/config.py`](../backend/app/config.py) for the full list, and [`deploy/.env.prod.example`](../deploy/.env.prod.example) for production.

## What comes next

1. Deploy the API and desk app to your own server.
2. Live updates to the desk (WebSockets).
3. Claims workflow, editor approval and the fact-check library.
4. Media and AI checks as background jobs (Celery): OCR, transcription, reverse image search, Claude analysis.
5. Importing earlier reports from the Google Sheet.
