# Q-pip for VENDII: the messaging hub, the Help chat and the team workspace

VENDII's **Help** button (support chat with VENDII's own team) and the **team workspace** of business accounts run on
[OpenQCore Q-pip](https://github.com/Mo-eid200/Q-PIP). The VENDII side is already built
(`backend/src/vendii/modules/integrations/`, `frontend/src/components/live/SupportChat.tsx`,
`frontend/src/app/[locale]/account/workspace/`). It switches on as soon as a Q-pip server is reachable.

```
vendii.net (Vercel) ──embed.js──► chat.vendii.net (Q-pip, VM in vendii-prod)
vendii-api (Cloud Run) ──X-Platform-Key──► chat.vendii.net/api/v1/integrations/*   companies, plans, people
chat.vendii.net ──signed webhook──► vendii-api /v1/integrations/qpip/webhook       read receipts, notifications
chat.vendii.net ──► OpenQCore API                                                  translation, AI replies
```

Q-pip never reads VENDII's database. VENDII creates one Q-pip company per business account, signs people in with
single-use SSO tokens, and keeps the plan and status in step. Q-pip keeps its own data (SQLite on its disk).

## Why a VM and not Cloud Run

Q-pip stores its database and files on local disk. Cloud Run wipes the disk whenever an instance restarts, so the
chats would disappear. A small Compute Engine VM in the same project keeps them on a persistent disk with daily
snapshots. Moving Q-pip to PostgreSQL (Neon) for Cloud Run is on its roadmap for when one server is no longer enough.

## 1. Create the server (Cloud Shell, once)

Open [Cloud Shell](https://shell.cloud.google.com) in the `vendii-prod` project and run:

```bash
gcloud config set project vendii-prod
REGION=europe-west3; ZONE=europe-west3-a
gcloud services enable compute.googleapis.com

# A fixed public address, so DNS never has to change.
gcloud compute addresses create qpip-ip --region "$REGION"
gcloud compute addresses describe qpip-ip --region "$REGION" --format='value(address)'   # note this IP

# Daily disk snapshots, kept 14 days.
gcloud compute resource-policies create snapshot-schedule qpip-daily --region "$REGION" \
  --daily-schedule --start-time 02:00 --max-retention-days 14 --on-source-disk-delete keep-auto-snapshots \
  --storage-location "$REGION"

# The server: 2 vCPU (shared), 2 GB RAM, 20 GB disk, Debian 12, Shielded VM.
gcloud compute instances create qpip --zone "$ZONE" --machine-type e2-small \
  --image-family debian-12 --image-project debian-cloud \
  --boot-disk-size 20GB --boot-disk-type pd-balanced --boot-disk-auto-delete=no \
  --address qpip-ip --tags qpip \
  --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring
gcloud compute disks add-resource-policies qpip --zone "$ZONE" --resource-policies qpip-daily

# Web traffic only (SSH keeps using the project's existing rule).
gcloud compute firewall-rules create qpip-web --network default --direction INGRESS \
  --allow tcp:80,tcp:443 --target-tags qpip
```

`--boot-disk-auto-delete=no` keeps the data disk even if the VM is deleted by mistake.

## 2. DNS (Cloudflare)

Add an **A** record `chat` → the IP from step 1, **DNS only** (grey cloud) so the server can get its HTTPS certificate.
Check it before going on: `dig +short chat.vendii.net` shows the IP.

## 3. Settings for the Q-pip server

Connect to the server and make the two keys (keep both in your password manager):

```bash
gcloud compute ssh qpip --zone europe-west3-a
# on the server:
openssl rand -hex 32        # → PLATFORM_API_KEY, shared with VENDII
openssl rand -base64 32     # → BACKUP_ENCRYPTION_KEY, keep a copy away from the server
```

Write the settings **before** installing, so the first start already uses them (the owner account is created then):

```bash
sudo install -d -m 755 /opt/qpip
sudo tee /opt/qpip/.env > /dev/null <<'EOF'
QPIP_MODE=saas
PUBLIC_URL=https://chat.vendii.net
DATA_DIR=/var/lib/qpip
TRUST_PROXY=1
HSTS=1
OWNER_EMAIL=<your owner email>
OWNER_PASSWORD=<a strong password>
OWNER_REQUIRE_2FA=1
PLATFORM_API_KEY=<the hex value>
OPENQCORE_API_KEY=<an OpenQCore key for Q-pip>
FRAME_ANCESTORS="https://vendii.net https://www.vendii.net"
BACKUP_ENCRYPTION_KEY=<the base64 value>
VAPID_SUBJECT=mailto:support@vendii.net
EOF
sudo chmod 600 /opt/qpip/.env
```

`FRAME_ANCESTORS` must name the sites: the business dashboard inside **Account → Workspace** only loads inside the
sites listed there.

## 4. Install Q-pip on the server

The Q-pip repository is private, so the server gets a read-only deploy key:

```bash
sudo apt-get update && sudo apt-get install -y git
ssh-keygen -t ed25519 -f ~/.ssh/qpip_deploy -N "" -C "qpip@vendii-prod"
cat ~/.ssh/qpip_deploy.pub
```

On GitHub: **Mo-eid200/Q-PIP → Settings → Deploy keys → Add deploy key**, paste the key, leave **Allow write access**
off. Then, still on the server:

```bash
git config --global core.sshCommand "ssh -i ~/.ssh/qpip_deploy -o StrictHostKeyChecking=accept-new"
git clone git@github.com:Mo-eid200/Q-PIP.git ~/Q-PIP
cd ~/Q-PIP && sudo bash deploy/install.sh chat.vendii.net saas
curl -fsS https://chat.vendii.net/api/v1/health
```

This installs Node.js 22, the `qpip` service, nginx with a Let's Encrypt certificate and WebSockets, and a nightly
encrypted backup. It keeps the `.env` you wrote. Data lives in `/var/lib/qpip`.

Open `https://chat.vendii.net/owner/`, sign in as the owner and turn on two-step sign-in (the console asks for it).

## 5. VENDII's support company

In the owner console: **Companies → New company**, name `VENDII Support`, admin email `support@vendii.net`, plan
`Enterprise`. Copy its company id (`t_…`). Then:

- In that company's dashboard (**/admin/**): **Integrations → Allowed websites** → `https://vendii.net`
  and `https://www.vendii.net`, and add the support team under **People**.
- In VENDII's owner dashboard: **Settings → `qpip.support_tenant_id`** → the company id. The Help button appears.

## 6. Settings on VENDII

Use the same names in your local `.env` (with the local values from `.env.example`) and on Cloud Run, so the two never
drift apart. On Cloud Run:

```bash
gcloud run services update vendii-api --region europe-west3 --update-env-vars \
VENDII_QPIP_BASE_URL=https://chat.vendii.net,\
VENDII_QPIP_PUBLIC_URL=https://chat.vendii.net,\
VENDII_QPIP_PLATFORM_KEY=<the same PLATFORM_API_KEY>,\
VENDII_QPIP_WEBHOOK_URL=https://<vendii-api address>/v1/integrations/qpip/webhook,\
VENDII_INTEGRATIONS_ENC_KEY=<python -c "import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())">
```

`VENDII_INTEGRATIONS_ENC_KEY` seals the workspaces' secrets in VENDII's database: set it once and never change it
without re-sealing, or existing workspaces can't be opened.

## 7. Check it

1. vendii.net → **Help** → write a message → it arrives in the support company's inbox at `chat.vendii.net/app/`.
2. A business account on a plan with the workspace → **Account → Workspace → Turn on** → the team chat opens, and the
   **Dashboard** view loads inside VENDII.

## 8. The messaging hub (support, listing chats and the messages bar)

Q-pip 4.5+ can carry all of VENDII's conversations. How they are split and linked:

| Space | Who | What |
| --- | --- | --- |
| **VENDII hub** (one Q-pip company, `vendii:hub`) | everyone with a VENDII account, by SSO | support from VENDII's team (teams, agents, assignment, presence); chats between a buyer and a seller about one listing |
| **Business team space** (one Q-pip company per business, `vendii:<account id>`) | the business's people | the team's own chat and support inbox, on the business's paid plan (unchanged) |

- **Support:** a signed-in person writes from the messages bar; Q-pip routes it to a team (General support, Billing,
  Trust & Safety, Mediation, Jobs) and to the least busy agent who is online. Staff whose VENDII role has
  `messaging.read` sign in as agents, `messaging.write` + `staff.read` (or `*`) as admins, and only after their
  authenticator code when the dashboard asks for one. Everyone else is a customer.
- **Listing chats:** only VENDII opens one (`POST /v1/messaging/listing-chat`), one per buyer per listing. On the
  selling side: the seller, or for a business the person who answers for it (the listing's agent, then who posted it,
  then the owner), and the broker if any. A business owner, admin or manager can hand a chat to another of its
  people (`PUT /v1/messaging/listing-chats/{key}/answerer`). Nobody can add people or reach a stranger.
- **"Message seller"** (Q-pip 4.5.3 or later): when listing chats open in the hub and the bar is on the page, the
  button opens the chat in the bar at once, with the listing on top and a ready first line ("Hi! Is "…" still
  available?") that the buyer sends or changes. Nothing is sent for them, and the seller sees the chat from the
  buyer's first message, which carries the listing as a card. Without the bar (hidden on that device, or chats in
  VENDII's own messenger) the page shows its message box, filled with the same line. `GET /v1/messaging/dock`
  returns `listing_chats: "hub" | "vendii"` for this.
- **Closing:** when a listing is sold, rented, ended, refused or removed, the worker job `messaging_hub` (every
  minute) closes its chats: both sides keep the history and can't write. If the listing comes back, they reopen.
  Job ads keep VENDII's own messenger (hiring is built on it).
- **Privacy:** staff can read a listing chat only after one of its people reports it (**Messaging → Reported**).
- VENDII's own messenger now closes a listing chat the same way, except while a VENDII deal is still under way for
  it, for a job's applicants, and for a guest or tenant whose stay or lease was agreed.

Everyone's settings live in the **Communications center** in the side menu:

- **People and businesses** (`/account/communications`): where their conversations are (messages, older chats, the
  team chat), the messages bar on their own device, status, last seen, read receipts, sounds and desktop alerts.
  A business's owner, admins and managers also see **Who answers buyers** and can hand a buyer's chat to another
  person on the team.
- **VENDII's own support account** (dashboard → **Communications center**, `/admin/messaging`): the steps below.

Switch it on in VENDII's dashboard, **Communications center** (needs `messaging.write`):

1. **Connect the hub.** Paste the "VENDII Support" company id from step 5 (`t_…`) in **Support company id in
   Q-pip** on the same page, then press Connect: that company is kept (its people and history stay), becomes the hub,
   and its id is saved to `qpip.support_tenant_id`, so the Help button keeps working for visitors. The box starts
   with the current setting; left empty, Connect makes a new company.
2. **Sync agents**, then tick who answers in each support team.
3. **Where new listing chats open:** VENDII messenger (default) or Messaging hub. Existing chats stay where they are.
4. **Messages bar:** the LinkedIn-style bar for signed-in people, with VENDII first and each business team space
   after it. It is on by default (migration `0047`) and shows once the hub is connected; the owner can turn it off
   here, and each person can hide it on their own device. People who are not signed in keep the Help button.
   Its **look** is one of five skins (Neon, Aurora, Sunset, Ocean, Glass): the owner picks the site's default on the
   same page (`messaging.dock_skin`), and each account can pick its own in its Communications center
   (`messaging.presence.dock_skin`, empty follows the site). The bar's status is the person's VENDII status (the one in
   the header), synced both ways, and a click anywhere on the page or Esc folds the bar away. Skins, status sync and
   folding need Q-pip 4.5.1 or later on the Q-pip server.
   A soft chime plays in the bar for a new message from someone else (Q-pip 4.6.1 or later), following the person's
   **Sounds** setting in the Communications center; never while they are busy, or for the chat they are reading.

   **Who sees what** (Q-pip 4.5.2 or later): the bar follows the account chosen in the sidebar. On their own
   account a person sees their listing chats (as the buyer, or on their own listings) and their chats with VENDII
   support. Acting for a business they see its team space (team chat and groups), the chats on the business's
   listings that they answer, and the business's chats with VENDII support. Every listing chat is tagged with the
   buyer's, the owner's and the broker's accounts, and the hub token lists the accounts the person may act for.

   **A business's team** (migration `0049`): owners and admins add colleagues from **Team** or the Communications
   center by an invitation to the colleague's work address, on the company's domain (the one it confirmed, else its
   website's; free mailboxes are refused). VENDII mails a link that works for 7 days; the colleague opens it, signs in
   to their own account (or creates one) and accepts. Only then are they on the team, with the work address kept on
   their membership and marked as confirmed, and from there they get the team space in the bar. Invitations can be
   sent again or withdrawn, and show in **All data → Team invitations**. Nobody is added without accepting.

   **Company groups** (migration `0050`, Q-pip 4.6.0 or later): owners and admins make the business's internal groups
   (a department, a branch, a project team) in the Communications center and pick who is in each from the team, with
   group admins. VENDII keeps the list and sends it to the business's team chat, where each group is a chat that
   nobody can rename or change the people of from inside. Someone who leaves the company leaves its groups. Groups
   made before the team chat is on wait and go to it when it's turned on. **All data → Company groups** shows whether
   each one reached the chat.

No new environment variable: the hub uses the same `VENDII_QPIP_*` and `VENDII_INTEGRATIONS_ENC_KEY` as above, and the
same webhook address (the company id in each event says which company it is from). Migration `0046` adds the two
tables and the two settings.

## Updating Q-pip

```bash
gcloud compute ssh qpip --zone europe-west3-a
cd ~/Q-PIP && git pull && sudo bash deploy/install.sh chat.vendii.net saas && sudo systemctl restart qpip
```

The installer keeps `/opt/qpip/.env`. Database changes run by themselves on start, and every open chat reloads to the
new version.

## Restoring

Daily disk snapshots: **Compute Engine → Snapshots**, create a disk from the one you want and attach it to a new VM.
Nightly encrypted backups are in `/var/lib/qpip/backups`; `npm run restore` in `/opt/qpip` decrypts them (see Q-pip's
`docs/guide/self-hosting.md`).
