# Desk app (first version)

The desk app is the private website the Willow Health Media team uses to work on reports. It lives in [`desk-app/`](../desk-app/). It's plain HTML, CSS and JavaScript with no build step, and it talks only to the Kweli Afya API in [`backend/`](../backend/).

## What it does

| Screen | What you can do |
|---|---|
| **Sign in** | Enter your personal desk access code. You stay signed in until you close the browser tab. |
| **Alerts** | Possible outbreaks: incident reports of the same kind from one county within 72 hours, grouped automatically and rated low, medium or high. Record when the county health team was told, and close the alert when it's dealt with. The tab shows how many are active (red if any are high). |
| **Reports** | See new reports first. Filter by status, type, county or who they're assigned to, and search by reference, place or words in the report. The list refreshes every minute. |
| **One report** | Read the full report, see the photos, and spot pictures already sent with other reports. Show the reporter's contact details (logged), change the status, assign it, and add desk notes. |
| **Fact-checks** | The internal fact-check library. Start a fact-check from a claim report (or from scratch), link other reports of the same claim, write the verdict, headline, explanation and sources, and send it to an editor for approval. |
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

- Story leads: turn reports into briefs for the newsroom
- Single sign-on and two-factor sign-in
- Deploying the desk app to the server alongside the API
