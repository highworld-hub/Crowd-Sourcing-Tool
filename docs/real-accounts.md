# Going live: real accounts and keys

Everything built so far runs on test settings. This is the list of real accounts to create before going public, where each key goes, and the one test that proves it works.

**Rules for every key**

- Keys go only in `deploy/.env` on the server (readable by root only: `chmod 600 deploy/.env`), or in `.env` on a PC for testing. Never in the code, GitHub, email or chat.
- Set a **spend limit or budget alert** on every paid account, so nothing can run up a bill.
- After changing `deploy/.env`, restart the API: `docker compose -f compose.prod.yaml up -d api`.
- Use one account per service owned by Willow Health Media (not a staff member's personal account), with at least two people who can sign in to it.

## Checklist

| # | Service | What you need | Setting(s) | Cost | Test that proves it works |
|---|---|---|---|---|---|
| 1 | **Server** | A Linux server (Ubuntu), at least 2 CPUs and 4 GB memory; 8 GB if you choose the `medium` transcription model | — | Monthly hosting | `/health` answers `{"ok": true}` (step 7) |
| 2 | **Domain** | Control of your domain's DNS, to add `api.` (and later `desk.`) addresses | `KWELI_API_DOMAIN`, `KWELI_PUBLIC_API_URL` | Usually included | The API address opens with a padlock (HTTPS) |
| 3 | **Microsoft 365 sign-in** | An app registration in Entra (15 minutes, a Microsoft 365 admin). Guide: [sign-in.md](sign-in.md) | `KWELI_MS_TENANT_ID`, `KWELI_MS_CLIENT_ID`, `KWELI_MS_CLIENT_SECRET`, `KWELI_DESK_MEMBERS`, `KWELI_DESK_EDITORS` | Included in Microsoft 365 | Each desk member signs in with Microsoft and two-step verification. Then set `KWELI_ACCESS_CODES_ENABLED=false`. Note the client secret's expiry date. |
| 4 | **Claude (Anthropic)** | An account at console.anthropic.com, an API key, a monthly spend limit | `KWELI_ANTHROPIC_API_KEY` | Per use: about 3 to 5 US cents per photo reading | **Read with Claude** on one photo; **Draft with Claude** on one story lead |
| 5 | **Google Cloud Vision** | A Google Cloud project with the Cloud Vision API and billing on, an API key restricted to that API, a budget alert | `KWELI_GOOGLE_VISION_API_KEY` | Free monthly allowance, then per search | **Search the web for this photo** on a picture you know is online (a news photo) |
| 6 | **Hive** | An account at thehive.ai, a project with AI-generated image and video detection, its API key. Ask about NGO or newsroom pricing | `KWELI_HIVE_API_KEY` | Per check | **Check for AI** on one known AI-generated picture and one real photo. Hive's documentation didn't state the upload field name; if the check says "answer couldn't be read" or "refused", tell the developer so the request can be adjusted |
| 7 | **Email** | An email account that can send (for Google Workspace, an app password), and the desk address that receives alerts | `KWELI_SMTP_HOST`, `KWELI_SMTP_PORT`, `KWELI_SMTP_USER`, `KWELI_SMTP_PASSWORD`, `KWELI_SMTP_FROM`, `KWELI_NOTIFY_EMAIL` | Usually included | Send a TEST incident report; the desk gets the email |
| 8 | **Transcription** | No account: it runs on the server. Choose the model | `KWELI_TRANSCRIPTION=local`, `KWELI_WHISPER_MODEL=small` (or `medium`) | Free (uses server memory) | Record a short voice note in Kiswahili and one in English; check the transcripts. The first one downloads the model (small: about 470 MB) |
| 9 | **Secrets made on the server** | Generated once, never reused from testing | `KWELI_CONTACT_KEY` (**keep a safe copy offline**: without it, contact details and photo GPS can't be read), `KWELI_IP_HASH_SALT`, the database password | Free | The API starts; a TEST report's contact details open on the desk |
| 10 | **Google Sheet (until the server is live)** | Update the script for the new Link column: [setup-google-sheet.md](setup-google-sheet.md#updating-the-script-later) | — | Free | A TEST claim with a link shows the link in the sheet |
| 11 | **Website (WordPress)** | Admin access, your website address | Form `parentOrigin` in `report-form/config.js`; the WordPress embed: [embed-in-wordpress.md](embed-in-wordpress.md) | — | The form shows on your site; recording a video and a voice note works on a phone |
| 12 | **Report form endpoint** | Switch the form from the Google Sheet to the API | `endpoint` in `report-form/config.js` | — | A report sent from your website appears on the desk, with video and voice note options now visible |

## Before going public

- **Privacy notice** on your website, covering: what reports collect (text, photos, videos, voice notes, location if shared, contact details if given); that photo and video metadata, including location, is kept privately to check reports; that Anthropic (Claude), Google (reverse image search) and Hive (AI-image check) process photos and report text when the desk uses those checks; how long data is kept; and how to ask for a report to be deleted.
- **ODPC registration** (Office of the Data Protection Commissioner), as a data controller and processor, listing the processors above.
- **A native Kiswahili speaker** checks all the form's Kiswahili wording.
- **Delete the TEST reports** on the server, or start the server with an empty database (the usual way).

## Ongoing

- Calendar reminders for: the Microsoft client secret's expiry, and a monthly look at each provider's spending.
- To remove a person: take them off `KWELI_DESK_MEMBERS` (and `KWELI_DESK_EDITORS`) and restart the API; disable their Microsoft account if they leave.
- If a key leaks: revoke it at the provider, create a new one, put it in `deploy/.env`, restart.
