# Email

VENDII's email system follows OpenQCore's: one branded layout, a sender per kind of email, and announcements
sent in batches to people who asked for them. Everything goes out through Resend.

## How it fits together

| Piece | Where |
|---|---|
| Layout (dark VENDII shell, logo, brand accent, legal footer, RTL for Arabic) | `backend/src/vendii/modules/notify/emails/layout.html` |
| Blocks (badge, title, facts card, Outlook-safe button, copy-link box, security note, steps, small markdown) | `notify/design.py` |
| Words: every email in English, Albanian, Italian and Arabic | `notify/templates.py` (COPY) and `notify/copy_more.py` |
| Sending, the sender of each kind, suppression, one-click unsubscribe header | `notify/channels.py` |
| Which emails a person gets, unsubscribe tokens | `notify/prefs.py` |
| Welcome, security alerts, colleague joined, sold/rented, new job applicant | `notify/account_mail.py` (event worker) |
| Announcements (news and offers) | `notify/broadcasts.py`, Dashboard → Announcements |
| Delivery log, bounces, complaints | `notify/email_log.py`, Dashboard → Email |

Copy can be changed per language without a deploy: Dashboard → data → UI strings, namespace `emails`, key
`<template>.<part>` (subject, title, subtitle, body, steps, cta, notice, foot).

See every email without sending anything:

```bash
cd backend && vendii emails preview --out email-previews   # then open email-previews/index.html
```

## Who each email comes from

A reply goes back to the same address, which has its own mailbox in Dashboard → Inbox.

| Address | Emails |
|---|---|
| `no-reply@vendii.net` (`VENDII_MAIL_FROM`) | codes, listings, messages, offers, bookings, viewings, jobs |
| `security@vendii.net` (`VENDII_MAIL_FROM_SECURITY`) | security alerts |
| `billing@vendii.net` (`VENDII_MAIL_FROM_BILLING`) | invoices and credit notes |
| `team@vendii.net` (`VENDII_MAIL_FROM_TEAM`) | team invitations, colleague joined, team chat |
| `support@vendii.net` (`VENDII_MAIL_FROM_SUPPORT`) | welcome, mediation, marketing orders |
| `news@vendii.net` (`VENDII_MAIL_FROM_NEWS`) | announcements |

All of them have defaults, so none has to be set. Each must be on the domain verified in Resend.
`VENDII_MAIL_LOGO_URL` changes the logo (default: `<site>/email/vendii-logo.png`).

## Where it lives in the dashboard

| Page | What it is for | Permission |
| --- | --- | --- |
| `/admin/inbox` | The team inbox: every VENDII address (support@, info@, marketing@, admin@, security@, billing@, team@, news@). Read, reply from the address, write a new message, close, mark spam. **Assigned to me** and **Nobody has it yet** filters with counts; pick who handles each conversation; **internal notes** the customer never sees; **saved replies** (`{name}` becomes the person's first name). | `inbox.read` / `inbox.write` |
| `/admin/r/mailboxes` | Add or change an address: sender name, signature, who gets a notice when mail arrives, catch-all. Linked from the inbox as **Addresses**. | `inbox.write` |
| `/admin/email` | Every email the platform sent and what the receiving server said (sent, delivered, bounced, spam…), plus addresses we stopped writing to. | `system.read` |
| `/admin/email/templates` | Every email in every language, drawn by the same code that sends it, with sample data: subject, From, Reply-To, design and plain text. **Send me a test** goes only to your own address, marked [TEST]. | `system.read` |
| `/admin/email/invitations` | Every company team invitation: who, which company, joined or not, and the delivery status of its email. | `system.read` |
| `/admin/news` | Announcements to people who switched on news. | `ads.read` / `ads.write` |
| `/account/notifications` | Each user's own email switches, with news off until they turn it on. | signed in |

## Rules

- Codes, invoices, security alerts and team invitations always go out. Everything else can be turned off per kind
  in the account's email settings or from the link at the foot of the email.
- News and offers are opt-in: off until the person turns them on. Each announcement carries a one-click unsubscribe
  (RFC 8058) and is checked again at send time.
- An address that bounced for good or reported spam is never written to again, except for sign-in codes.
- The welcome goes once, and only to an address its owner proved.

## DNS for vendii.net (Resend)

Copy the exact values from Resend → Domains → vendii.net; the records are:

| Type | Name | Value |
|---|---|---|
| TXT | `resend._domainkey` | the DKIM key Resend shows (`p=…`) |
| MX | `send` | the value Resend shows, like `feedback-smtp.eu-west-1.amazonses.com`, priority 10 |
| TXT | `send` | `v=spf1 include:amazonses.com ~all` |
| TXT | `_dmarc` | `v=DMARC1; p=none; rua=mailto:info@vendii.net` (later `p=quarantine`) |
| MX | `@` (receiving, for the team inbox) | the value Resend shows under Receiving, like `receive.forge.rmta.net` or `inbound-smtp.<region>.amazonaws.com`, with the lowest priority on the domain |

The receiving MX replaces any other MX on the root (for example Cloudflare Email Routing). On Cloudflare, mail
records are always "DNS only" (grey cloud).
