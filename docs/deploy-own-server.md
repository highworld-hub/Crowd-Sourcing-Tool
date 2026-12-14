# Run the Kweli Afya API on your own server

Everything runs in Docker on one Linux server: the API, PostgreSQL with PostGIS, Redis, and Caddy for HTTPS. Photos are stored on the server's disk.

## What you need

- **A Linux server** (Ubuntu 24.04 LTS recommended) with at least 2 CPUs, 4 GB of memory and 50 GB of disk. Use an SSD and encrypt the disk if the host allows it.
- **A domain name** for the API, for example `api.kweliafya.org`, with a DNS **A record** pointing at the server's public IP address.
- **Open ports 80 and 443** from the internet. Allow SSH only from your office or a VPN, and close everything else.

## 1. Prepare the server

```bash
# Docker Engine and the compose plugin
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER   # then log out and back in

# Firewall
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable

# Automatic security updates
sudo apt install -y unattended-upgrades
```

## 2. Get the code

```bash
sudo mkdir -p /opt/kweli-afya && sudo chown $USER /opt/kweli-afya
git clone https://github.com/highworld-hub/Crowd-Sourcing-Tool.git /opt/kweli-afya
cd /opt/kweli-afya/deploy
```

## 3. Fill in the settings

```bash
cp .env.prod.example .env
chmod 600 .env
nano .env
```

| Setting | What to put |
|---|---|
| `KWELI_API_DOMAIN` | The API's address, for example `api.kweliafya.org` |
| `ACME_EMAIL` | An address for HTTPS certificate notices |
| `POSTGRES_PASSWORD` | Output of `openssl rand -base64 32` |
| `KWELI_IP_HASH_SALT` | Output of `openssl rand -base64 32` |
| `KWELI_CONTACT_KEY` | Generated with the command in the file. **Keep a copy offline**: without it, stored contact details can't be read. |
| `KWELI_ALLOWED_ORIGINS` | Where the form is served from, for example `["https://highworld-hub.github.io"]` |

## 4. Start it

```bash
docker compose -f compose.prod.yaml up -d --build
docker compose -f compose.prod.yaml ps          # all services "running" or "healthy"
curl https://api.kweliafya.org/health           # {"ok":true,"db":true}
```

The API creates its database tables on start-up. Caddy gets an HTTPS certificate in the first minute or so.

## 5. Give the desk access

Create one token per person. The token is shown once; send it to them privately.

```bash
docker compose -f compose.prod.yaml run --rm api python -m app.tokens new amina
```

Add the printed `amina:…` line to `KWELI_DESK_TOKENS` in `.env`, for example `["amina:3f2a…","brian:9c1d…"]`. Then restart the API:

```bash
docker compose -f compose.prod.yaml up -d api
```

To remove someone's access, delete their entry and restart. Tokens are a stopgap: single sign-on with two-factor authentication replaces them when the desk app is built.

## 6. Point the form at the API

In `report-form/config.js`, set:

```js
endpoint: "https://api.kweliafya.org/v1/reports",
```

Commit and push; GitHub Pages republishes the form. Send a test report and check it with:

```bash
curl -H "Authorization: Bearer <your token>" https://api.kweliafya.org/v1/desk/reports
```

## 7. Back up every night

```bash
chmod +x backup.sh
sudo crontab -e
# add:
15 2 * * *  cd /opt/kweli-afya/deploy && ./backup.sh >> /var/log/kweli-backup.log 2>&1
```

Backups go to `/var/backups/kweli-afya` and are kept for 14 days. **Copy them off the server as well**, encrypted, to another machine or storage.

**Test a restore** at least once before launch, on a separate machine:

```bash
docker compose -f compose.prod.yaml exec -T db pg_restore -U kweli -d kweli --clean < db-YYYYMMDD-HHMMSS.dump
```

## Updating

```bash
cd /opt/kweli-afya && git pull
cd deploy && docker compose -f compose.prod.yaml up -d --build
```

Database changes run automatically on start-up.

## Day-to-day checks

| What | Command |
|---|---|
| Is it up? | `curl https://api.kweliafya.org/health` |
| API logs | `docker compose -f compose.prod.yaml logs -f api` |
| Disk space | `df -h` and `docker system df` |
| Latest backup | `ls -lh /var/backups/kweli-afya \| tail` |

## Security notes

- Only Caddy (ports 80 and 443) is reachable from outside. The database and Redis are on a private Docker network with no published ports.
- **Contact details** are encrypted in the database. **Network addresses** are stored only as salted hashes.
- **Photos** are re-encoded on arrival, which strips all metadata, including GPS location.
- The **audit log** records every report received and every desk view, contact-detail view, photo view, status change and note. The database refuses any change to or deletion of its entries. Someone with full administrator access to the server could still remove that safeguard, so keep server access to as few people as possible.
- **API documentation** at `/docs` is turned off in production.
