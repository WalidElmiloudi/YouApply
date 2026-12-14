# E-mail integration

Applications are sent from **your own mailbox**, so replies come straight back to you. Three account types are
supported, plus a demo outbox.

| Type | Auth | What the app can do |
|---|---|---|
| Gmail | OAuth 2.0 (`gmail.send`, `gmail.compose`) | send, and save Gmail drafts |
| Outlook / Microsoft 365 | OAuth 2.0 (`Mail.Send`, `User.Read`, `offline_access`) | send |
| SMTP | username + app password | send |
| Demo outbox (demo mode only) | none | writes `.eml` files to `data/generated_applications/outbox/`, sends nothing |

Tokens and passwords are encrypted with Fernet (`ENCRYPTION_KEY`) and never returned by the API.
Disconnecting an account deletes them.

## Safety rules

The sender refuses to send unless **all** of these hold:

1. The application was approved by you, or by an automatic rule you explicitly authorised (Settings → Sending & automation).
2. Sending is not paused.
3. The recipient is a public address found in the offer or on the company's official website, and has not opted out.
4. The daily limit (default 10) is not reached.
5. You have not contacted this recipient or company within the cool-down (default 30 days), and have not applied to this job before.
6. Fewer than 3 attempts have failed.

Every attempt is recorded in the application history.

## Gmail (Google Cloud)

1. Go to <https://console.cloud.google.com/> and create a project.
2. **APIs & Services → Library**: enable the **Gmail API**.
3. **OAuth consent screen**: choose *External*, fill in the app name and support e-mail, then add the scopes
   `.../auth/gmail.send`, `.../auth/gmail.compose`, `openid` and `email`. While the app is in *Testing*, add your
   Google account under **Test users**.
4. **Credentials → Create credentials → OAuth client ID** → *Web application*. Add the authorised redirect URI:
   ```
   {PUBLIC_API_URL}/api/v1/email-accounts/oauth/gmail/callback
   # e.g. http://localhost:8000/api/v1/email-accounts/oauth/gmail/callback
   ```
5. Put the client id and secret in `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, then restart the backend.
6. In the dashboard: **Settings → E-mail accounts → Connect Gmail**.

`gmail.send` and `gmail.compose` are *sensitive* scopes. For personal use, keeping the app in Testing mode with
yourself as test user is enough. Publishing it for other people requires Google's verification.

## Outlook / Microsoft 365 (Entra ID)

1. Go to <https://entra.microsoft.com/> → **App registrations → New registration**.
2. Supported account types: *Accounts in any organizational directory and personal Microsoft accounts*
   (keep `MICROSOFT_TENANT=common`), or a single tenant (set `MICROSOFT_TENANT` to its id).
3. Redirect URI (platform *Web*):
   ```
   {PUBLIC_API_URL}/api/v1/email-accounts/oauth/outlook/callback
   ```
4. **Certificates & secrets → New client secret**. Copy the value.
5. **API permissions → Microsoft Graph → Delegated**: add `Mail.Send`, `User.Read` and `offline_access`.
6. Set `MICROSOFT_CLIENT_ID` and `MICROSOFT_CLIENT_SECRET` in `.env`, restart, then use **Connect Outlook**.

## SMTP

Use an **app password** rather than your main password:

| Provider | Host | Port |
|---|---|---|
| Gmail (with 2-Step Verification, App passwords) | `smtp.gmail.com` | 587 |
| Outlook.com | `smtp-mail.outlook.com` | 587 |
| Yahoo | `smtp.mail.yahoo.com` | 587 |

STARTTLS is used on 587, implicit TLS on 465.

## Testing safely

* Keep `DEMO_MODE=true` until you are satisfied: messages go to `data/generated_applications/outbox/*.eml`.
* **Send test to myself** (Settings → E-mail accounts) sends one message to your own address.
* The automated test suite replaces every sender with an in-memory mock and never sends e-mail.
