# Kweli Afya

**Kweli Afya by Willow Health Media** is a health verification portal for Kenya. Members of the public report health events and claims. The verification desk checks them against official health sources, and verified material goes to county health teams and to the Willow Health Media newsroom.

This repository starts with the public piece: **a report form you can embed in the Willow Health Media WordPress site.** The verification desk and backend come next (see the roadmap below).

## What's here

| Folder | What it is |
|---|---|
| [`report-form/`](report-form/) | The embeddable report form. Plain HTML, CSS and JavaScript, no build step. English and Kiswahili, photo capture from the phone camera. |
| [`apps-script/`](apps-script/) | Google Apps Script that saves reports to a Google Sheet and photos to a private Drive folder. A temporary backend until the real API exists. |
| [`wordpress/kweli-afya-report/`](wordpress/kweli-afya-report/) | WordPress plugin. Adds the `[kweli_afya_report]` shortcode and a settings page. |
| [`backend/`](backend/) | The real Kweli Afya API: FastAPI, PostgreSQL with PostGIS, encrypted contact details, photo checks and fingerprints, an audit log, and desk endpoints. See [docs/backend.md](docs/backend.md). |
| [`desk-app/`](desk-app/) | The verification desk: sign in, report inbox, report page (photos, contact, status, assignment, notes), fact-checks with editor approval, and county map. Plain HTML, CSS and JavaScript, no build step. See [docs/desk-app.md](docs/desk-app.md). |
| [`deploy/`](deploy/) | Production setup for your own server: Docker Compose, Caddy (automatic HTTPS) and nightly backups. See [docs/deploy-own-server.md](docs/deploy-own-server.md). |
| [`compose.yaml`](compose.yaml) | Local development: database, Redis, the API with live reload, and the desk app at `http://localhost:8080` |
| [`docs/`](docs/) | Setup guides. |
| [`prototype/`](prototype/) | The clickable prototype of the whole platform and its README. It's the design reference for what comes next. |
| [`.github/workflows/`](.github/workflows/) | Publishes `report-form/` to GitHub Pages on every push to `main`. |

## How a report travels

```
Willow Health Media website (WordPress)
  └─ [kweli_afya_report] shortcode ─► frame showing report-form/ (hosted on GitHub Pages)
                                          │  reporter fills in the form, adds photos
                                          ▼
                                   Google Apps Script web app
                                          ├─► "Reports" sheet: one row per report
                                          ├─► private Drive folder: photos
                                          └─► optional email to the desk for incidents
```

## Work on it in VS Code

1. Open this folder in VS Code. Accept the recommended extensions when asked.
2. To preview the form, right-click `report-form/index.html` and choose **Open with Live Server**.
3. With `endpoint` empty in `report-form/config.js`, the form runs in **demo mode**: everything works and you get a reference number, but nothing is saved.

## Go live

1. [Set up the Google Sheet and Apps Script](docs/setup-google-sheet.md), then put its `/exec` URL in `report-form/config.js`.
2. Push to GitHub and turn on GitHub Pages. Then [add the form to WordPress](docs/embed-in-wordpress.md).

## About the form

- **Report types:** "something happening now" (an incident) or "a claim or rumour".
- **Fields:** the 47 counties, plus place, start time and people affected for incidents, or the channel where a claim was seen.
- **Photos:** up to 3, from the camera or the phone's gallery. They're resized to 1600 px and re-encoded in the browser before sending. This keeps uploads small on mobile data and removes GPS location data from the files.
- **Contact details** are optional and never shown publicly.
- **Spam:** a hidden field and a timing check catch simple bots.
- **Accessibility:** works with a keyboard and screen readers, with large touch targets for phones.
- **Brand:** Willow Health Media colours and fonts. The background is transparent, so the form sits naturally on your page.

## Roadmap

1. **Now: report form and Google Sheet**, so reports start coming in.
2. **In progress: the real backend.** The intake API and database are built and tested on GitHub (see `backend/`). Once it runs on your server, the form only changes its `endpoint`.
3. **In progress: the verification desk.** Built so far (`desk-app/`): inbox, report page, assignment, notes, county map, fact-checks with editor approval, outbreak alerts, story leads, a dashboard, Claude photo reading and story lead drafts, photo metadata checks, reverse image search, Sign in with Microsoft with two-factor sign-in, videos recorded at the scene, voice notes with transcripts, AI-generated image checks, and links to the posts behind claims. Next: deploying to your own server.
4. **Then: going live.** Every real account and key to set up, with a test for each: [docs/real-accounts.md](docs/real-accounts.md). After that, WhatsApp intake.

The full plan is in [`prototype/README.md`](prototype/README.md).

## Before a public launch

Health reports are sensitive personal data under Kenya's Data Protection Act 2019:

- Register with the Office of the Data Protection Commissioner (ODPC).
- Complete a data protection impact assessment.
- Keep the Google Sheet and Drive folder private to the desk.
- Have a native-speaking health communicator review the Kiswahili text in `report-form/i18n.js`.
