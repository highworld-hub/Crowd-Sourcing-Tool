# Desk app (first version)

The desk app is the private website the Willow Health Media team uses to work on reports. It lives in [`desk-app/`](../desk-app/). It's plain HTML, CSS and JavaScript with no build step, and it talks only to the Kweli Afya API in [`backend/`](../backend/).

## What it does

| Screen | What you can do |
|---|---|
| **Sign in** | Enter your personal desk access code. You stay signed in until you close the browser tab. |
| **Reports** | See new reports first. Filter by status, type, county or who they're assigned to, and search by reference, place or words in the report. The list refreshes every minute. |
| **One report** | Read the full report, see the photos, and spot pictures already sent with other reports. Show the reporter's contact details (logged), change the status, assign it, and add desk notes. |
| **County map** | Kenya's 47 counties shaded by incident reports in the last 72 hours or claim reports in the last 30 days. Click a county to jump to its reports. |

Everything a desk user opens or changes is written to the audit log with their name: viewing a report, a photo or contact details, status changes, assignments and notes.

### Statuses

| Status | Meaning |
|---|---|
| New | Not looked at yet |
| Verifying | Someone is checking it |
| Confirmed | Checked and true. Pass incidents to the county health team. |
| Couldn't confirm | Checked, but no way to tell |
| False alarm | Checked and not true |
| Sent to fact-check | A claim that needs a full fact-check by the medical reviewers |
| Rejected | Spam, abuse or not a health report |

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

- **Access codes are temporary.** Each person has their own code and only its fingerprint (hash) is stored on the server. Before the desk is used by more than a handful of people, replace codes with single sign-on (for example Google Workspace) and two-factor sign-in.
- To remove someone's access, delete their line from `KWELI_DESK_TOKENS` and restart the API.
- The code is kept in the browser tab's session storage and is cleared when the tab closes. Use the desk only on work devices, and sign out on shared computers.
- Contact details are shown only when someone clicks **Show contact details**, and that click is logged.

## Next versions

- Fact-checks: internal verdicts and sources for claims
- Story leads: turn reports into briefs for the newsroom
- Outbreak alerts: a warning when one county gets many similar reports
- Single sign-on and two-factor sign-in
- Deploying the desk app to the server alongside the API
