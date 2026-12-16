# Desk sign-in: Sign in with Microsoft

Desk staff sign in with their Willow Health Media **Microsoft 365 work account**. Microsoft checks the password and the second step (two-factor sign-in); Kweli Afya never sees the password. Then Kweli Afya lets the person in only if their work email is on the desk team list.

## How it works

1. On the desk, **Sign in with Microsoft** sends the browser to the Kweli Afya API, which sends it on to Microsoft.
2. Microsoft asks for the work account, password and second step.
3. Microsoft sends the browser back to the API with a one-time code. The API swaps it for the person's identity (checking Microsoft's signature, that the account belongs to your organisation, and that the sign-in wasn't replayed).
4. If the email is on `KWELI_DESK_MEMBERS`, the desk opens. A sign-in lasts 12 hours (`KWELI_SESSION_HOURS`) or until **Sign out**.

Taking someone off `KWELI_DESK_MEMBERS` locks them out at once, even if they're signed in. Disabling their Microsoft account stops new sign-ins. Sign-ins, sign-outs and refusals are in the audit log, under the person's email.

## Set it up in Microsoft (about 15 minutes, needs a Microsoft 365 admin)

All in the **Microsoft Entra admin center**, [entra.microsoft.com](https://entra.microsoft.com):

1. **Register the app.** *Identity → Applications → App registrations → New registration.*
   - Name: `Kweli Afya desk`
   - Supported account types: **Accounts in this organizational directory only (single tenant)**
   - Redirect URI: platform **Web**, address `https://<your API address>/v1/auth/microsoft/callback`, for example `https://api.kweliafya.org/v1/auth/microsoft/callback`
   - For testing on your PC, add a second Web redirect URI later under *Authentication*: `http://localhost:8000/v1/auth/microsoft/callback`
2. **Copy two IDs** from the app's **Overview**: *Application (client) ID* and *Directory (tenant) ID*.
3. **Create a client secret.** *Certificates & secrets → New client secret.* Copy the **Value** straight away (it's shown once). Note its expiry date in your calendar: sign-in stops working when it expires, so create a new one before then.
4. **Permissions.** *API permissions:* `openid`, `profile`, `email` and `User.Read` (Microsoft Graph, delegated) are enough. Click **Grant admin consent**.
5. **Turn on two-factor sign-in** for staff, one of:
   - **Security defaults** (free): *Identity → Overview → Properties → Manage security defaults → Enabled.* Everyone must set up the Microsoft Authenticator app.
   - **Conditional Access** (needs Entra ID P1, included in Microsoft 365 Business Premium): a policy that requires multifactor authentication for the `Kweli Afya desk` app.
6. **Optional second lock:** *Enterprise applications → Kweli Afya desk → Properties → Assignment required → Yes*, then assign the desk staff under *Users and groups*. Microsoft then refuses everyone else before they reach Kweli Afya.

## Settings

Add to `.env` on your PC, or `deploy/.env` on the server, then restart the API (`docker compose up -d api`):

```
KWELI_MS_TENANT_ID=<Directory (tenant) ID>
KWELI_MS_CLIENT_ID=<Application (client) ID>
KWELI_MS_CLIENT_SECRET=<client secret Value>
KWELI_PUBLIC_API_URL=https://api.kweliafya.org        # http://localhost:8000 on your PC
KWELI_DESK_MEMBERS=["amina@willowhealthmedia.org","james@willowhealthmedia.org"]
KWELI_DESK_EDITORS=["amina@willowhealthmedia.org"]
```

- `KWELI_DESK_MEMBERS`: the work emails allowed into the desk.
- `KWELI_DESK_EDITORS`: who approves fact-checks (work emails). Have at least two.
- Keep the client secret only in `.env`. Never commit it or send it by email or chat.

## Retiring the access codes

While you test, the personal access codes keep working (under **Use an access code instead**). When everyone can sign in with Microsoft, switch them off:

```
KWELI_ACCESS_CODES_ENABLED=false
```

and remove `KWELI_DESK_TOKENS`. Then the only way in is a Microsoft work account with two-factor sign-in.

## If sign-in fails

The desk explains the reason. The common ones:

| Message | Fix |
|---|---|
| Your Microsoft account isn't on the Kweli Afya desk team | Add the work email to `KWELI_DESK_MEMBERS` and restart the API. |
| That Microsoft account belongs to another organisation | Sign in with the Willow Health Media work account, not a personal one. |
| Microsoft didn't complete the sign-in | Usually the second step wasn't finished. Try again. If it repeats, check the client secret hasn't expired and the redirect URI matches exactly. |
| Sign in with Microsoft isn't set up on this server | One of the three `KWELI_MS_*` settings is missing. |
