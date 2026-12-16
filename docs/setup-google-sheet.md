# Set up the Google Sheet that receives reports

Takes about 15 minutes. Use a Willow Health Media Google account, not a personal one.

## 1. Create the sheet

1. In Google Drive, create a new Google Sheet named **Kweli Afya reports**.
2. Share it only with the verification desk. Never make it public or "anyone with the link".

## 2. Add the script

1. In the sheet, open **Extensions › Apps Script**.
2. Delete the sample code in `Code.gs`, then paste in the whole of [`apps-script/Code.gs`](../apps-script/Code.gs).
3. Open **Project Settings** (the gear icon) and tick **Show "appsscript.json" manifest file in editor**. Back in the editor, replace that file's contents with [`apps-script/appsscript.json`](../apps-script/appsscript.json).
4. Save.

## 3. Run setup once

1. In the function menu at the top, choose **setup** and click **Run**.
2. Google asks for permission. Review it and allow. The script needs to edit this sheet, create a private Drive folder for photos, and send optional alert emails.
3. Check the sheet. It now has a **Reports** tab with headings, and your Drive has a private folder called **Kweli Afya report photos (private)**.

## 4. Deploy it as a web app

1. Click **Deploy › New deployment**. Choose the type **Web app**.
2. Set:
   - **Execute as:** Me
   - **Who has access:** Anyone

   "Anyone" means anyone can *send* a report. Nobody can read the sheet through this address.
3. Click **Deploy** and copy the **Web app URL**. It ends in `/exec`.
4. Open that URL in a browser. You should see `{"ok":true,"service":"kweli-afya-intake"}`.

## 5. Connect the form

In [`report-form/config.js`](../report-form/config.js), paste the URL:

```js
endpoint: "https://script.google.com/macros/s/AKfy.../exec",
```

Set `parentOrigin` to your website's address, for example `"https://willowhealthmedia.org"`. Commit and push; GitHub Pages republishes the form.

## 6. Optional: email alerts for incident reports

In Apps Script, open **Project Settings › Script properties** and add:

| Property | Value |
|---|---|
| `NOTIFY_EMAIL` | `desk@yourdomain.org` (several addresses can be separated by commas) |

Each new **incident** report then sends a short email without the reporter's contact details. Claims don't send email.

## Updating the script later

After changing `Code.gs`, use **Deploy › Manage deployments › Edit (pencil) › Version: New version › Deploy**. The URL stays the same.

## What lands in the sheet

| Column | Notes |
|---|---|
| Received (EAT) | Time in Nairobi |
| Reference | `IN-YYMMDD-XXXX` for incidents, `KA-YYMMDD-XXXX` for claims. The reporter sees this number. |
| Type, Language, County, Place, Category, Started, Affected, Channel | From the form |
| Report text | Stored as plain text. Text that starts with `=` is stored as text, never as a formula. |
| Photos | Links to the photos in the private Drive folder |
| Contact | Only if the reporter gave it. Keep this column restricted. |
| Status, Assigned to, Desk notes | For the desk to fill in. Status has a dropdown. |
| Embedded on | Which website the form was on |
| Link | Claims: the post or video the reporter saw (TikTok, Facebook, YouTube, X and so on). Only web addresses are kept. Open it from a work computer without signing in. Added at the end of the sheet the first time a report needs it. |

## Limits of this setup

- **Data protection:** a Google Sheet is a stopgap. Health reports are sensitive personal data under Kenya's Data Protection Act 2019. Before a public launch, check with your data protection adviser where Google stores this data, and plan the move to the real Kweli Afya backend.
- **Spam:** hidden-field and timing checks plus a cap of 60 reports a minute stop simple bots. If you get targeted spam, add Cloudflare Turnstile, which needs a small change to both the form and the script.
- **Volume:** Apps Script handles a few thousand reports a day comfortably.
